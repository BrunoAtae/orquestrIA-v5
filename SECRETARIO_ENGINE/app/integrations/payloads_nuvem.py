"""F7: a forma de cada pedido das integrações na nuvem (lista FECHADA; campo a mais é recusado)."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.core.contracts import TaskType


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgendaLer(_P):
    dia: str = Field(default="hoje", max_length=10)

    @field_validator("dia")
    @classmethod
    def _dia(cls, v: str) -> str:
        if v not in ("hoje", "amanha"):
            date.fromisoformat(v)
        return v


def _com_fuso(v: str) -> str:
    d = datetime.fromisoformat(v)
    if d.tzinfo is None:
        raise ValueError("a hora precisa de fuso")
    return d.isoformat()


class AgendaCriar(_P):
    titulo: str = Field(min_length=1, max_length=200)
    inicio: str                              # "AAAA-MM-DD" (dia inteiro) ou ISO com fuso
    fim: Optional[str] = None

    @field_validator("inicio", "fim")
    @classmethod
    def _hora(cls, v: Optional[str]) -> Optional[str]:
        if v is None or len(v) == 10:
            return v if v is None else date.fromisoformat(v).isoformat()
        return _com_fuso(v)

    @model_validator(mode="after")
    def _ordem(self):
        if self.fim is not None and (len(self.fim) == 10) != (len(self.inicio) == 10):
            raise ValueError("início e fim do mesmo jeito (os dois com hora ou os dois só com data)")
        return self


class EmailLer(_P):
    horas: int = Field(default=24, ge=1, le=168)
    limite: int = Field(default=20, ge=1, le=50)


class SpotifyTocar(_P):
    """Um só de três: `busca` (o nome do que tocar: música, banda, playlist ou podcast, nessa ordem; `tipo`
    restringe quando a pessoa disse qual é), `playlist` (o nome de uma playlist DELA) ou `estilo` ("rock")."""
    busca: Optional[str] = Field(default=None, min_length=1, max_length=120)
    tipo: Optional[Literal["musica", "banda", "playlist", "podcast"]] = None
    playlist: Optional[str] = Field(default=None, min_length=1, max_length=120)
    estilo: Optional[str] = Field(default=None, min_length=2, max_length=60)

    @model_validator(mode="after")
    def _um_so(self):
        if sum(x is not None for x in (self.busca, self.playlist, self.estilo)) != 1:
            raise ValueError("diga o que tocar, a playlist ou o estilo (um dos três)")
        if self.tipo is not None and self.busca is None:
            raise ValueError("o tipo só vale junto com a busca")
        return self


class SpotifyPausar(_P):
    pass


class SpotifyPlaylists(_P):
    pass


MODELOS: dict[TaskType, type[_P]] = {
    TaskType.INT_AGENDA_LER: AgendaLer,
    TaskType.INT_AGENDA_CRIAR: AgendaCriar,
    TaskType.INT_EMAIL_LER: EmailLer,
    TaskType.INT_SPOTIFY_TOCAR: SpotifyTocar,
    TaskType.INT_SPOTIFY_PAUSAR: SpotifyPausar,
    TaskType.INT_SPOTIFY_PLAYLISTS: SpotifyPlaylists,
}
LEITURAS = frozenset({TaskType.INT_AGENDA_LER, TaskType.INT_EMAIL_LER, TaskType.INT_SPOTIFY_PLAYLISTS})


def validar(tipo: TaskType | str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        modelo = MODELOS[TaskType(tipo)]
    except (KeyError, ValueError):
        raise ValueError(f"tipo fora das integrações: {tipo}") from None
    try:
        return modelo.model_validate(payload or {}).model_dump(mode="json")
    except (ValidationError, ValueError) as e:
        primeiro = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
        raise ValueError(f"pedido com campo errado: {primeiro}"[:300]) from None


__all__ = ["MODELOS", "LEITURAS", "validar"]
