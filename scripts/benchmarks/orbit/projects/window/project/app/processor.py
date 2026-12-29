"""The processor: one event in, the emissions it causes out."""
from __future__ import annotations

from app.emitter import Emitter
from app.events import EventSource
from app.gc import GarbageCollector
from app.merger import Merger
from app.sessions import SessionManager
from app.types import Clock, Emission, Event


class Processor:

    def __init__(self, gap: int, retention: int, max_lifetime: int) -> None:
        self.clock = Clock()
        self.source = EventSource(self.clock)
        self.sessions = SessionManager(self.clock, gap, Merger())
        self.emitter = Emitter(gap)
        self.gc = GarbageCollector(retention, max_lifetime, gap)

    def register_source(self, source: str) -> None:
        self.source.register_source(source)

    def process(self, event: Event) -> list[Emission]:
        self.source.ingest(event)
        self.sessions.process_event(event)
        return self._settle()

    def advance_time(self, ticks: int = 1) -> list[Emission]:
        self.source.advance_time(ticks)
        return self._settle()

    def _settle(self) -> list[Emission]:
        """Fire what is complete, then forget what is over."""
        watermark = self.source.watermark
        emissions = []
        for session in sorted(self.sessions.all_sessions(), key=lambda s: (s.key, s.start)):
            emission = self.emitter.evaluate(session, watermark)
            if emission is not None:
                emissions.append(emission)
        for session in self.gc.collect(self.sessions.all_sessions(), watermark):
            self.sessions.remove_session(session)
        return emissions
