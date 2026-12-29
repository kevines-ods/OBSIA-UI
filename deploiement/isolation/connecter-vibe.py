"""Connexion de vibe sans navigateur sur la machine : affiche l'adresse seule, puis attend.

À lancer sous l'utilisateur de l'agent, avec le python de vibe. La clé n'est jamais affichée.
"""
import asyncio
import sys

from vibe.setup.auth.api_key_persistence import persist_api_key, resolve_api_key_provider
from vibe.setup.auth.browser_sign_in import BrowserSignInService
from vibe.setup.auth.http_browser_sign_in_gateway import HttpBrowserSignInGateway
from vibe.setup.auth.onboarding_context import OnboardingContext


async def connecter(fournisseur):
    service = BrowserSignInService(HttpBrowserSignInGateway(
        browser_base_url=fournisseur.browser_auth_base_url,
        api_base_url=fournisseur.browser_auth_api_base_url,
        allow_origin_rewrite=fournisseur.browser_auth_allow_origin_rewrite))
    try:
        essai = await service.start_attempt()
        print("\nOuvre cette adresse en entier (valable 10 minutes) :\n")
        print(essai.sign_in_url)
        print("\nJ'attends ta connexion...", flush=True)
        return await service.complete_attempt(essai)
    finally:
        await service.aclose()


fournisseur = OnboardingContext.load().provider
try:
    recu = asyncio.run(connecter(fournisseur))
except KeyboardInterrupt:
    sys.exit("\nAnnulé.")
except Exception as exc:
    sys.exit(f"\nÉchec : {exc}")
verdict = persist_api_key(resolve_api_key_provider(fournisseur), recu)
print("\nVibe est connecté." if verdict == "completed" else f"\nClé non enregistrée : {verdict.split(':')[0]}")
sys.exit(verdict != "completed")
