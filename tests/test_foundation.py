import pytest
from django.contrib.auth.models import Group


@pytest.mark.django_db
def test_only_the_two_business_role_groups_are_available():
    assert set(Group.objects.values_list("name", flat=True)) == {
        "Administrador",
        "Usuario",
    }


def test_fictional_account_fixtures_have_their_expected_roles(
    administrador_ficticio, usuario_ficticio
):
    assert set(administrador_ficticio.groups.values_list("name", flat=True)) == {
        "Administrador"
    }
    assert set(usuario_ficticio.groups.values_list("name", flat=True)) == {"Usuario"}


def test_settings_require_a_secret_key():
    import os
    import subprocess
    import sys
    from pathlib import Path

    environment = os.environ.copy()
    environment.pop("DJANGO_SECRET_KEY", None)
    environment["DJANGO_SETTINGS_MODULE"] = "config.settings"
    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY" in result.stderr


def test_settings_require_the_database_password():
    import os
    import subprocess
    import sys
    from pathlib import Path

    environment = os.environ.copy()
    environment.pop("DB_PASSWORD", None)
    environment["DJANGO_SECRET_KEY"] = "test-only-" + "not-for-deployment"
    environment["DJANGO_SETTINGS_MODULE"] = "config.settings"
    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode != 0
    assert "DB_PASSWORD must be set" in result.stderr


@pytest.mark.parametrize(
    "variable", ["EXPEDIENTES_MAX_INTENTOS", "EXPEDIENTES_PLAZO_LECTURA"]
)
def test_settings_reject_non_positive_reading_limits(variable):
    import os
    import subprocess
    import sys
    from pathlib import Path

    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "tests.settings", variable: "0"},
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode != 0
    assert f"{variable} must be a positive integer" in result.stderr


def test_lockfile_pins_every_direct_requirement():
    import re
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1]
    lock = (raiz / "requirements.txt").read_text(encoding="utf-8").lower()
    for linea in (raiz / "requirements.in").read_text(encoding="utf-8").splitlines():
        pin = linea.split("#")[0].split(";")[0].strip().lower()
        # pip-compile en Linux omite las fijadas solo para Windows (tzdata, colorama).
        assert not pin or re.search(rf"^{re.escape(pin)}[ ;\\]", lock, re.M), (
            f"{pin} falta en requirements.txt: añádela a mano al final, con su hash."
        )
