"""Zostavenie aplikácie: jediné miesto, kde sa vytvárajú konkrétne závislosti (Dependency Inversion)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import time as clock

from database import (
    Database,
    LedgerRepository,
    PlanRepository,
    ProfileRepository,
    SessionRepository,
    UserRepository,
    seed_demo_data,
)

from .ai.annotator import MenuAnnotator
from .ai.cache import JsonFileCache
from .ai.client import LLMClient
from .ai.pairing import PairingScorer
from .ai.preferences import PreferenceMatcher
from .ai.sides import SideChecker
from .auth.service import AuthService
from .auth.throttle import LoginThrottle
from .config import Settings
from .menu.service import MenuFileCache, MenuService
from .services.calendar import CalendarService, load_or_create_secret
from .services.cart import CartService, PurchaseService
from .services.nutrition import NutritionService
from .services.planning import PlanService
from .services.prefetch import MenuPrefetcher, parse_times
from .services.recommend import RecommendService
from .services.report import ReportService


@dataclass
class Container:
    settings: Settings
    db: Database
    menus: MenuService
    annotator: MenuAnnotator
    pairing: PairingScorer
    auth: AuthService
    preferences: ProfileRepository
    ledger: LedgerRepository
    cart: CartService
    purchases: PurchaseService
    recommender: RecommendService
    reports: ReportService
    prefetcher: MenuPrefetcher
    calendar: CalendarService
    nutrition: NutritionService
    planner: PlanService


def build_container(settings: Settings) -> Container:
    data = settings.data_dir
    llm = LLMClient(settings.llm_base_url, settings.llm_api_key, settings.model, settings.reasoning_effort)
    menus = MenuService(settings.menu_base_url, MenuFileCache(data / "menu_cache.json"))
    annotator = MenuAnnotator(llm, JsonFileCache(data / "annotations_cache_v4.json"),  # v4: + sacharidy, tuky, vláknina, cukry, soľ
                              SideChecker(llm, JsonFileCache(data / "side_check_cache.json")))
    pairing = PairingScorer(llm, JsonFileCache(data / "pairing_cache.json"))
    db = Database(settings.database_url, seeder=seed_demo_data if settings.demo_mode else None)
    preferences, ledger = ProfileRepository(db), LedgerRepository(db)
    auth = AuthService(UserRepository(db), SessionRepository(db), LoginThrottle(), settings.session_days)
    cart = CartService(menus, annotator, ledger)
    recommender = RecommendService(menus, annotator, pairing, PreferenceMatcher(llm), preferences, ledger)
    lunch = (parse_times(settings.calendar_lunch) or (clock(11, 30),))[0]
    planner = PlanService(recommender, preferences, PlanRepository(db), ledger)
    calendar = CalendarService(recommender, preferences, ledger,
                               load_or_create_secret(settings.calendar_secret, data / "calendar_secret"), lunch,
                               planner=planner)
    return Container(
        settings=settings, db=db, menus=menus, annotator=annotator, pairing=pairing, auth=auth,
        preferences=preferences, ledger=ledger, cart=cart, purchases=PurchaseService(cart, ledger),
        recommender=recommender,
        reports=ReportService(ledger),
        prefetcher=MenuPrefetcher(menus, annotator, pairing, parse_times(settings.prefetch_times)),
        calendar=calendar,
        nutrition=NutritionService(ledger, preferences, annotator.cache.get),
        planner=planner,
    )
