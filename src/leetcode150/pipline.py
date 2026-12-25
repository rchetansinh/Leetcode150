from collections.abc import Callable, Iterator, Sequence
from typing import Any, overload


class Pipeline:
    """A sequential processing pipeline of callable steps."""

    def __init__(self, *steps: Callable[[Any], Any], name: str = "Pipeline") -> None:
        self.name = name
        self._steps: list[Callable[[Any], Any]] = list(steps)

    def add(self, step: Callable[[Any], Any]) -> "Pipeline":
        self._steps.append(step)
        return self

    def run(self, data: Any) -> Any:
        result = data
        for step in self._steps:
            result = step(result)
        return result

    def __len__(self) -> int:
        return len(self._steps)

    def __iter__(self) -> Iterator[Callable[[Any], Any]]:
        return iter(self._steps)

    @overload
    def __getitem__(self, index: int) -> Callable[[Any], Any]: ...

    @overload
    def __getitem__(self, index: slice) -> "Pipeline": ...

    def __getitem__(
        self, index: int | slice
    ) -> Callable[[Any], Any] | "Pipeline":
        if isinstance(index, slice):
            return Pipeline(*self._steps[index], name=self.name)
        return self._steps[index]

    def __repr__(self) -> str:
        step_names = ", ".join(
            getattr(step, "__name__", repr(step)) for step in self._steps
        )
        return f"{self.__class__.__name__}({step_names}, name={self.name!r})"
