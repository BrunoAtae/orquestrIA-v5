"""F3, Tarefa 7: arquivos de publicação no Railway (Dockerfile, .dockerignore, railway.json, requirements-nuvem)."""
import json
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _ler(nome: str) -> str:
    return (RAIZ / nome).read_text(encoding="utf-8")


def test_dockerignore_barra_segredos():
    linhas = {x.strip() for x in _ler(".dockerignore").splitlines() if x.strip() and not x.startswith("#")}
    for item in (".env", ".env*", "*.toml", "tests", "**/__pycache__", "07_SISTEMA_DADOS", "*.json"):
        assert item in linhas, item
    assert "!config.nuvem.exemplo.toml" in linhas  # o único toml que entra


def test_requirements_nuvem_sem_coisas_do_windows():
    txt = _ler("requirements-nuvem.txt")
    pacotes = {re.split(r"[<>=;\[ ]", x.strip())[0].lower() for x in txt.splitlines()
               if x.strip() and not x.strip().startswith("#")}
    # pandas saiu desta lista na junção da Frente B: o Maestro (F6) na nuvem faz as contas em tabelas com ele.
    for fora in ("uiautomation", "playwright", "keyring", "pytest"):
        assert fora not in pacotes, fora
    for dentro in ("fastapi", "uvicorn", "pydantic", "cryptography", "tzdata"):
        assert dentro in pacotes, dentro


def test_railway_tem_healthcheck():
    cfg = json.loads(_ler("railway.json"))
    assert cfg["deploy"]["healthcheckPath"] == "/vivo"
    assert cfg["deploy"]["restartPolicyType"] == "ON_FAILURE"
    assert cfg["build"]["builder"] == "DOCKERFILE"


def test_dockerfile_sem_root_e_comando_nuvem():
    txt = _ler("Dockerfile")
    assert re.search(r"^FROM python:3\.12-slim", txt, re.M)
    assert re.search(r"^USER (?!root)\w+", txt, re.M)
    assert 'CMD ["python", "main.py", "nuvem"]' in txt
    assert "requirements-nuvem.txt" in txt
    assert "ENV" not in txt.split("CMD")[0] or "SUPABASE" not in txt  # nenhuma variável de segredo na imagem


def test_config_exemplo_so_grava_em_pasta_temporaria():
    import tomllib
    cfg = tomllib.loads(_ler("config.nuvem.exemplo.toml"))
    for chave, valor in cfg.items():
        if isinstance(valor, str) and (valor.startswith("/") or re.match(r"^[A-Za-z]:", valor)):  # um caminho
            assert valor.startswith("/tmp/"), f"{chave} = {valor}: o disco do Railway é temporário"


# ----------------------------------------------------------------- arquivos na RAIZ do repositório
# O Railway olha a raiz. Com estes dois arquivos, ele monta o servidor sem precisar configurar "Root Directory".
TOPO = RAIZ.parent


def test_dockerfile_da_raiz_monta_so_a_pasta_do_servidor():
    txt = (TOPO / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^FROM python:3\.12-slim", txt, re.M)
    assert "COPY SECRETARIO_ENGINE/requirements-nuvem.txt" in txt and "COPY SECRETARIO_ENGINE/ ." in txt
    assert re.search(r"^USER (?!root)\w+", txt, re.M)
    assert 'CMD ["python", "main.py", "nuvem"]' in txt
    assert "SUPABASE" not in txt


def test_dockerignore_da_raiz_barra_tudo_fora_do_servidor_e_segredos():
    linhas = [x.strip() for x in (TOPO / ".dockerignore").read_text(encoding="utf-8").splitlines()
              if x.strip() and not x.startswith("#")]
    assert linhas[0] == "*" and "!SECRETARIO_ENGINE" in linhas
    for item in ("SECRETARIO_ENGINE/**/.env*", "SECRETARIO_ENGINE/**/*.toml", "SECRETARIO_ENGINE/**/*.json",
                 "SECRETARIO_ENGINE/tests", "SECRETARIO_ENGINE/07_SISTEMA_DADOS", "SECRETARIO_ENGINE/**/*.pem",
                 "SECRETARIO_ENGINE/**/*.key"):
        assert item in linhas, item
    assert linhas.index("!SECRETARIO_ENGINE/config.nuvem.exemplo.toml") > linhas.index("SECRETARIO_ENGINE/**/*.toml")
