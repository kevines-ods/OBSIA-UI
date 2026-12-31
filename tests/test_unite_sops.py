#!/usr/bin/env python3
"""« sops est introuvable » dans le journal du service — la faute au PATH.

Une unité utilisateur systemd démarre avec un PATH minimal
(`/usr/local/bin:/usr/bin:/bin:…`) : `~/.local/bin`, où sops s'installe souvent
depuis github.com/getsops/sops, n'y figure pas. Le terminal, lui, le trouvait —
`migrer-secrets` a marché — et l'unité bouclait sur « sops est introuvable »,
dans `data/serveur.log`.

Le correctif vit à l'installation : `installer-unite` résout le chemin ABSOLU de
sops (`command -v sops`) et l'écrit dans l'unité
(`Environment=OBSIA_UI_SOPS=/chemin/absolu/sops`) ; le mode `service` emploie
celui-là au lieu de compter sur le PATH. sops introuvable à l'installation n'est
plus une unité qui bouclera : c'est un refus net, au moment où on peut agir.

Ce qui s'éprouve ici : le texte de l'unité écrite, et le lanceur en mode
`service` avec le PATH d'une unité — sans gestionnaire systemd réel, comme
partout ailleurs (faux `systemctl`, faux `sops`).

    python3 tests/test_unite_sops.py
"""

import os
import subprocess
import unittest
from pathlib import Path

import fake_sops  # noqa: E402
import test_lanceur_secrets as socle  # noqa: E402
import test_nouveau_jeton as base  # noqa: E402

#: Le PATH d'une unité, en plus court encore : ni `~/.local/bin`, ni le dossier
#: du faux sops. Les outils des contrôles (`ss`, `curl`) y sont.
PATH_MINIMAL = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


class UniteEtSops(socle.PreparationSecrets, base.OutilsDuLanceur):
    """L'unité et le lanceur : le chemin absolu passe de l'une à l'autre."""

    def lancer_avec(self, *commandes: str, env=None) -> subprocess.CompletedProcess:
        return base.dire_ss_absent(self, subprocess.run(
            [str(self.script), *commandes],
            cwd=self.dossier,
            env={**os.environ, "OBSIA_UI_ENV": str(self.env), **(env or {})},
            capture_output=True,
            text=True,
            timeout=90,
        ))

    def env_sans_path(self) -> None:
        """Le `.env` du test, sans la ligne qui met le faux sops dans le PATH.

        C'est le `.env` d'une machine réelle : il ne touche pas à PATH. Le faux
        sops ne sera donc joignable que par son chemin absolu — ce que l'unité
        notera.
        """
        texte = self.env.read_text(encoding="utf-8")
        self.env.write_text(
            "".join(
                ligne for ligne in texte.splitlines(True) if not ligne.startswith("PATH=")
            ),
            encoding="utf-8",
        )

    def binaire_sops(self) -> Path:
        return Path(self.sops.bacs) / "sops"

    def installer_unite(self, env=None) -> tuple:
        """Lance `installer-unite` loin de ~/.config, avec un faux systemctl."""
        systemctl = Path(self.sops.bacs) / "systemctl"
        systemctl.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        systemctl.chmod(0o755)
        xdg = self.dossier / "config"
        resultat = self.lancer_avec(
            "installer-unite", env={"XDG_CONFIG_HOME": str(xdg), **(env or {})}
        )
        return resultat, xdg / "systemd" / "user" / f"{self.nom_unite}.service"

    # ------------------------------------------------- l'unité écrite

    def test_l_unite_porte_le_chemin_absolu_de_sops(self):
        """Un PATH suffit au terminal, pas à l'unité : l'unité emporte le chemin.

        `command -v sops` est résolu ici, dans l'environnement où il répond, et
        le résultat est écrit dans le fichier de l'unité — la seule chose que le
        service relira au démarrage.
        """
        resultat, unite = self.installer_unite()

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        texte = unite.read_text(encoding="utf-8")
        binaire = self.binaire_sops()
        self.assertTrue(binaire.is_absolute())
        self.assertIn(f'Environment="OBSIA_UI_SOPS={binaire}"', texte)
        # Il n'est pas seulement là : c'est bien le sops qui répondrait ici.
        self.assertTrue(os.access(binaire, os.X_OK))
        self.assertNotIn("OBSIA_UI_SOPS=sops\n", texte)

    def test_l_unite_borne_la_memoire_du_service(self):
        """Le 2026-12-15, le service a pris 12,7 Go sans borne. Dernier filet,
        derrière la garde de l'interface (5 Go) : freiner à 6 Go, couper à 10.
        """
        resultat, unite = self.installer_unite()

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        lignes = unite.read_text(encoding="utf-8").splitlines()
        self.assertIn("MemoryHigh=6G", lignes)
        self.assertIn("MemoryMax=10G", lignes)

    def _refus_du_chemin(self, caractere: str) -> None:
        """Un chemin que systemd ne peut pas recopier tel quel : refus d'unité."""
        perilleux = self.dossier / f"sops{caractere}i" / "sops"
        perilleux.parent.mkdir(parents=True)
        perilleux.write_text(
            Path(self.binaire_sops()).read_text(encoding="utf-8"), encoding="utf-8"
        )
        perilleux.chmod(0o755)

        resultat, unite = self.installer_unite(env={"OBSIA_UI_SOPS": str(perilleux)})
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("systemd", sortie)
        self.assertIn(str(perilleux), sortie)
        self.assertFalse(unite.exists(), f"unité écrite malgré le refus : {unite}")

    def test_l_unite_porte_le_path_du_shell_qui_installe(self):
        """Le service ne doit son PATH à personne d'extérieur (épreuve VM du
        2026-11-18 : le DefaultEnvironment du user.conf était la seule raison
        que l'unité trouvait sops). Le PATH du shell qui installe suit l'unité,
        quoté pour systemd : un chemin avec espace reste entier, un `$` y est
        doublé — `$` seul subirait l'expansion systemd.
        """
        avec_espace = self.dossier / "un dossier avec espace$chose"
        avec_espace.mkdir(parents=True, exist_ok=True)
        path_instal = (
            f"{avec_espace}{os.pathsep}"
            f"{self.binaire_sops().parent}{os.pathsep}{PATH_MINIMAL}"
        )
        resultat, unite = self.installer_unite(env={"PATH": path_instal})

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        texte = unite.read_text(encoding="utf-8")
        ligne_path = [
            l for l in texte.splitlines() if l.startswith('Environment="PATH=')
        ]
        self.assertEqual(len(ligne_path), 1, str(ligne_path))
        # Le dossier avec espace reste entier (guillemets), le `$` y est
        # doublé — `$` seul subirait l'expansion systemd.
        attendu = f"{avec_espace}".replace("$chose", "$$chose")
        self.assertIn(attendu, ligne_path[0])
        # Le sops du shell d'installation reste visible de l'unité : c'est
        # le but du portage (le PATH minimal ne voit pas ~/.local/bin).
        self.assertIn(f"{self.binaire_sops().parent}:", ligne_path[0])

    def test_un_path_avec_un_pour_cent_est_refuse(self):
        """`%` est un spécificateur systemd : un PATH qui en porte ne s'écrit pas."""
        path = f"{self.dossier}/cent%borne{os.pathsep}{PATH_MINIMAL}"
        resultat, unite = self.installer_unite(
            env={"PATH": path, "OBSIA_UI_SOPS": str(self.binaire_sops())}
        )
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("PATH", sortie)
        self.assertIn("%", sortie)
        self.assertFalse(unite.exists(), f"unité écrite malgré le refus : {unite}")

    def test_un_chemin_avec_un_pour_cent_est_refuse(self):
        """`%` est un spécificateur systemd : `%i` deviendrait autre chose."""
        self._refus_du_chemin("%")

    def test_un_chemin_avec_un_guillemet_est_refuse(self):
        """Un guillemet dans `Environment="…"` casserait la ligne de l'unité."""
        self._refus_du_chemin('"')

    def test_un_chemin_avec_un_antislash_est_refuse(self):
        """Un antislash est une échappement pour systemd : le chemin serait changé."""
        self._refus_du_chemin("\\")

    def test_les_autres_variables_d_environnement_sont_entre_guillemets(self):
        """Une espace dans `$HOME` ne doit pas couper la valeur en deux.

        `Environment=OBSIA_UI_ENV=/chemin avec espace` serait lu comme deux mots
        par systemd : `.env` introuvable, service en boucle. Entre guillemets, la
        valeur reste entière — pour le `.env` comme pour le venv.
        """
        espace = self.dossier / "un dossier avec espace"
        espace.mkdir(parents=True, exist_ok=True)
        env_deplace = espace / ".env"
        env_deplace.write_text(self.env.read_text(encoding="utf-8"), encoding="utf-8")
        env_deplace.chmod(0o600)
        venv = espace / "venv"
        (venv / "bin").mkdir(parents=True, exist_ok=True)
        python_factice = venv / "bin" / "python"
        python_factice.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        python_factice.chmod(0o755)

        resultat, unite = self.installer_unite(
            env={"OBSIA_UI_ENV": str(env_deplace), "OBSIA_UI_VENV": str(venv)}
        )

        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        texte = unite.read_text(encoding="utf-8")
        self.assertIn(" ", str(env_deplace))  # sans espace, l'épreuve ne dirait rien
        self.assertIn(f'Environment="OBSIA_UI_ENV={env_deplace}"', texte)
        self.assertIn(f'Environment="OBSIA_UI_VENV={venv}"', texte)

    def test_installer_unite_refuse_si_sops_est_introuvable(self):
        """Pas de sops : refus clair, pas une unité qui boucle au démarrage."""
        self.env_sans_path()

        resultat, unite = self.installer_unite(env={"PATH": PATH_MINIMAL})
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("sops", sortie)
        self.assertIn("introuvable", sortie)
        # Et l'unité n'est pas écrite : une unité sans chemin de sops boucle.
        self.assertFalse(unite.exists(), f"unité écrite malgré le refus : {unite}")
        self.assertNotIn("Environment=OBSIA_UI_SOPS=", sortie)

    # ------------------------------------------------- le service

    def test_le_mode_service_emploie_le_sops_note_dans_l_unite(self):
        """Le PATH de l'unité ne voit pas ~/.local/bin : le chemin noté, si.

        `service` est ce que l'unité lance. Sans `OBSIA_UI_SOPS`, il chercherait
        « sops » dans un PATH minimal et refuserait de démarrer — c'est le bug.
        Avec, il déchiffre et sert.
        """
        self.env_sans_path()
        env = {"PATH": PATH_MINIMAL, "OBSIA_UI_SOPS": str(self.binaire_sops())}

        resultat = self.lancer_avec("service", env=env)
        sortie = resultat.stdout + resultat.stderr

        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("FAUX-SERVEUR-A-LANCE", resultat.stdout)
        self.assertNotIn("sops est introuvable", sortie)
        # L'injection est bien passée par le sops noté, pas par un autre.
        self.assertNotEqual(self.execs_du_serveur(), [])

    @base.avant_les_outils
    def test_un_chemin_note_perime_est_refuse(self):
        """sops déplacé ou désinstallé : le chemin de l'unité ne répond plus."""
        self.env_sans_path()
        perime = self.dossier / "parti" / "sops"

        resultat = self.lancer_avec(
            "service", env={"PATH": PATH_MINIMAL, "OBSIA_UI_SOPS": str(perime)}
        )
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("OBSIA_UI_SOPS", sortie)
        self.assertIn("installer-unite", sortie)
        self.assertNotIn("FAUX-SERVEUR-A-LANCE", resultat.stdout)
        self.assertEqual(self.execs(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
