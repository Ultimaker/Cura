# Copyright (c) 2026 UltiMaker
# Cura is released under the terms of the LGPLv3 or higher.

import re
from typing import Optional

from UM.Settings.Interfaces import ContainerInterface
from UM.Settings.PropertyEvaluationContext import PropertyEvaluationContext
from UM.Settings.Validator import Validator, ValidatorState


_integer_list = re.compile(r"-?[0-9]+(?:\s*,\s*-?[0-9]+)*")


def toIntListConversion(value: str) -> str:
    """CuraEngine needs brackets, but the editor also accepts bare integers and lists."""
    value = value.strip()
    if not value or _integer_list.fullmatch(value):
        return f"[{value}]"
    return value


class IntListValidator(Validator):
    """Validate the effective list without preventing intermediate edits such as [10,]."""

    def __call__(self, value_provider: ContainerInterface, context: Optional[PropertyEvaluationContext] = None) -> ValidatorState:
        if context is not None:
            value_provider = context.rootStack()
        value = str(value_provider.getProperty(self._key, "value", context = context))
        if not (value.startswith("[") and value.endswith("]")):
            return ValidatorState.Invalid

        contents = value[1:-1].strip()
        return ValidatorState.Valid if not contents or _integer_list.fullmatch(contents) else ValidatorState.Invalid
