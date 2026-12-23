from unittest.mock import MagicMock, patch

import pytest
from PyQt6.QtCore import QEvent

from cura.CuraApplication import CuraApplication


@pytest.mark.parametrize("windows", [True, False])
def test_quitEventFilter(windows):
    application = MagicMock(spec = CuraApplication)

    # Check at the point of exit, since os._exit never returns.
    def exit_process(code):
        if windows:
            application.removeEventFilter.assert_called_once_with(application)
        else:
            application.removeEventFilter.assert_not_called()
        raise SystemExit(code)

    with patch("cura.CuraApplication.Platform.isWindows", return_value = windows), \
            patch("cura.CuraApplication.os._exit", side_effect = exit_process), \
            pytest.raises(SystemExit) as result:
        CuraApplication.event(application, QEvent(QEvent.Type(20)))

    assert result.value.code == 0
