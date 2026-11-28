"""API endpointy. Každý handler len zavolá službu z kontajnera; všetko okrem lístka vyžaduje prihlásenie."""
from __future__ import annotations

import time
from datetime import date as Date

from fastapi import APIRouter, Depends, Request, Response

from database import User

from ..auth.service import TooManyAttempts
from ..auth.throttle import LoginThrottle
from ..container import Container
from ..profiles import Prefs
from ..services.planning import PlanError
from ..services.recommend import Request as RecommendInput
from .deps import COOKIE_NAME, current_user_dependency, optional_user_dependency
from .schemas import (
    AvatarRequest,
    CartRequest,
    ChangeEmailRequest,
    ChangePasswordRequest,
    LedgerEntry,
    LoginRequest,
    RecommendRequest,
    RegisterRequest,
    RenameRequest,
)


def build_router(c: Container) -> APIRouter:
    api = APIRouter(prefix="/api")
    me = current_user_dependency(c)
    maybe_me = optional_user_dependency(c)
    ai_limiter = LoginThrottle(c.settings.ai_rate_limit, window_s=60) if c.settings.ai_rate_limit > 0 else None

    def profile_payload(user: User) -> dict:
        return {**user.public(), "prefs": c.preferences.get(user.id)[2].model_dump()}

    def start_session(response: Response, user: User, token: str) -> dict:
        response.set_cookie(COOKIE_NAME, token, max_age=c.settings.session_days * 86400, httponly=True,
                            samesite="lax", secure=c.settings.cookie_secure, path="/")
        return profile_payload(user)

    # --- účty a prihlásenie (verejné)
    @api.post("/auth/register", status_code=201)
    def register(req: RegisterRequest, response: Response):
        user, token = c.auth.register(req.email, req.name, req.password)
        return start_session(response, user, token)

    @api.post("/auth/login")
    def login(req: LoginRequest, response: Response):
        user, token = c.auth.login(req.email, req.password)
        return start_session(response, user, token)

    @api.post("/auth/logout")
    def logout(request: Request, response: Response):
        c.auth.logout(request.cookies.get(COOKIE_NAME))
        response.delete_cookie(COOKIE_NAME, path="/")
        return {"ok": True}

    # --- profil prihláseného používateľa
    @api.get("/me")
    def get_me(user: User = Depends(me)):
        return profile_payload(user)

    @api.patch("/me")
    def rename_me(req: RenameRequest, user: User = Depends(me)):
        return profile_payload(c.auth.rename(user, req.name))

    @api.patch("/me/email")
    def change_email(req: ChangeEmailRequest, user: User = Depends(me)):
        return profile_payload(c.auth.change_email(user, req.email, req.password))

    @api.patch("/me/password")
    def change_password(req: ChangePasswordRequest, user: User = Depends(me)):
        c.auth.change_password(user, req.current_password, req.new_password)
        return {"ok": True}

    @api.put("/me/avatar")
    def save_avatar(req: AvatarRequest, user: User = Depends(me)):
        return profile_payload(c.auth.update_avatar(user, req.avatar_url))

    @api.put("/me/preferences")
    def save_preferences(prefs: Prefs, user: User = Depends(me)):
        saved = c.preferences.save_prefs(user.id, prefs)
        c.planner.preferences_changed(user.id)  # neschválené návrhy plánu sa vyskladajú podľa nových preferencií
        return saved

    # --- jedálny lístok (verejný, je to verejný web TUKE)
    @api.get("/menu")
    def menu(date: str | None = None):
        return c.menus.get(date)

    @api.get("/annotations")
    def annotations(date: str | None = None, _: User | None = Depends(maybe_me)):
        """AI anotácie všetkých jedál dňa (a predpočítanie párovania príloh do cache)."""
        data = c.menus.get(date)
        items = [it for canteen in data["canteens"] for it in canteen["items"]]
        started = time.time()
        c.annotator.enrich(items)
        c.pairing.scores([canteen for canteen in data["canteens"] if canteen["items"]])
        return {"model": c.settings.model, "seconds": round(time.time() - started, 1),
                "items": {it["id"]: {**it["ai"], "needs_side": it["needs_side"], "side_src": it["side_src"],
                                     "side_reason": (it.get("side_check") or {}).get("reason", ""),
                                     "role": it["role"]} for it in items}}

    # --- AI odporúčanie
    @api.post("/recommend")
    def recommend(req: RecommendRequest, request: Request, user: User | None = Depends(maybe_me)):
        if ai_limiter:
            ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (
                request.client.host if request.client else "unknown")
            key = f"user:{user.id}" if user else f"ip:{ip}"
            if not ai_limiter.allow(key):
                raise TooManyAttempts("Príliš veľa požiadaviek na AI odporúčanie. Skús to o minútu.")
        canteens = list(dict.fromkeys(req.canteens + ([req.canteen] if req.canteen else [])))
        return c.recommender.recommend(user, RecommendInput(req.date, canteens, req.craving, req.tier, req.prefs))

    # --- košík a evidencia nákupov
    @api.post("/cart")
    def cart(req: CartRequest, user: User | None = Depends(maybe_me)):
        return c.cart.simulate(user.id if user else None, req.date, req.lines(), req.avoid_allergens)

    @api.post("/purchase")
    def purchase(req: CartRequest, user: User = Depends(me)):
        return c.purchases.confirm(user.id, req.date, req.lines(), req.avoid_allergens)

    @api.get("/ledger")
    def ledger_day(date: str, user: User = Depends(me)):
        return c.ledger.day(user.id, date)

    @api.post("/ledger")
    def ledger_add(entry: LedgerEntry, user: User = Depends(me)):
        """Ručne zadaný nákup mimo lístka (napr. káva v bufete) - ráta sa do denného súčtu."""
        c.ledger.add_manual(user.id, entry.date, entry.amount, entry.canteen, entry.is_eligible, entry.note)
        return c.ledger.day(user.id, entry.date)

    @api.put("/ledger/{entry_id}")
    def ledger_update(entry_id: int, entry: LedgerEntry, user: User = Depends(me)):
        """Oprava ručne zadaného nákupu; vráti prepočítaný denný súčet."""
        if not c.ledger.update_manual(user.id, entry_id, entry.date, entry.amount, entry.canteen,
                                      entry.is_eligible, entry.note):
            raise PermissionError("Upraviť sa dá iba vlastný ručne zadaný nákup.")
        return c.ledger.day(user.id, entry.date)

    @api.delete("/ledger/{entry_id}")
    def ledger_delete(entry_id: int, user: User = Depends(me)):
        return {"ok": c.ledger.delete_for_user(user.id, entry_id)}

    @api.get("/report")
    def report(month: str | None = None, user: User = Depends(me)):
        return c.reports.monthly(user.id, month)

    @api.get("/nutrition")
    def nutrition(date: Date, user: User = Depends(me)):
        """Zjedené kcal a bielkoviny (z potvrdených nákupov, odhad AI): deň + posledných 7 dní.
        Neplatný dátum odmietne FastAPI (422), nikdy nespadne."""
        return c.nutrition.overview(user.id, date.isoformat())

    # --- automatické plánovanie obedov na týždeň (režim je v preferenciách: auto_plan)
    @api.get("/plan")
    def plan_week(user: User = Depends(me)):
        return c.planner.week(user.id)

    @api.post("/plan/approve-all")
    def plan_approve_all(user: User = Depends(me)):
        return c.planner.approve_all(user.id)

    @api.post("/plan/{day}/{action}")
    def plan_action(day: Date, action: str, user: User = Depends(me)):
        """action: approve (schváliť) | swap (iný návrh) | skip (v ten deň nie)."""
        actions = {"approve": c.planner.approve, "swap": c.planner.swap, "skip": c.planner.skip}
        if action not in actions:
            raise PlanError("Neznáma akcia.")
        return actions[action](user.id, day.isoformat())

    # --- kalendár obedov (odber v Google / Apple / Outlook kalendári)
    def base_url(request: Request) -> str:
        return c.settings.public_url or str(request.base_url).rstrip("/")

    @api.get("/me/calendar")
    def my_calendar(request: Request, user: User = Depends(me)):
        """Osobný odkaz na kalendár; študent si ho raz pridá a návrhy obedov mu chodia samé."""
        url = f"{base_url(request)}/api/calendar/{c.calendar.token(user.id)}.ics"
        return {"url": url, "webcal": "webcal://" + url.split("://", 1)[1], "download": url + "?download=1"}

    @api.get("/calendar/{token}.ics", include_in_schema=False)
    def calendar_feed(token: str, request: Request, download: bool = False):
        """Verejné (kalendár sa nevie prihlásiť) - autorizuje podpísaný token v odkaze."""
        body = c.calendar.feed(token, base_url(request))
        disposition = "attachment" if download else "inline"
        return Response(body, media_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": f'{disposition}; filename="obedy-dotacka.ics"',
                                 "Cache-Control": "no-cache"})

    # --- demo pomôcky
    if c.settings.demo_mode:
        @api.post("/demo/offline")
        def demo_offline(on: bool = True):
            """Demo: zapne/vypne simulovaný výpadok webu jedálne (non-ideal B)."""
            c.menus.offline = on
            return {"offline": on}

    return api
