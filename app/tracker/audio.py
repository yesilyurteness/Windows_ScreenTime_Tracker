"""Tells whether an application is playing sound right now.

Only the process and the current output level of each audio session are read, never the
sound itself, its title or its source.
"""

import logging
from collections.abc import Iterator

import psutil
from comtypes import CLSCTX_ALL, COMError
from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
from pycaw.constants import DEVICE_STATE, EDataFlow
from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

logger = logging.getLogger(__name__)


def is_process_audible(process_name: str | None) -> bool:
    """Return True if a process with this name has audio output. Errors count as no sound.

    Processes are compared by name, not by PID: browsers play sound in a helper process
    that does not own the window. The level is the application's own output, so it does not
    matter whether the system volume is muted.
    """
    if process_name is None:
        return False
    try:
        return any(_has_name(pid, process_name) for pid in _playing_pids())
    except Exception as error:  # COM reports problems with several unrelated types.
        logger.debug("Audio sessions not readable: %s", type(error).__name__)
        return False


def _playing_pids() -> Iterator[int]:
    """Yield the process of each audio session with output, on all active output devices.

    The session state is not used. It stays active for several seconds after a video is
    paused, while the peak level drops to 0 at once.
    """
    devices = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(
        EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value
    )
    for device_index in range(devices.GetCount()):
        device = devices.Item(device_index)
        manager = device.Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None)
        sessions = manager.QueryInterface(IAudioSessionManager2).GetSessionEnumerator()
        for session_index in range(sessions.GetCount()):
            session = sessions.GetSession(session_index)
            if session.QueryInterface(IAudioMeterInformation).GetPeakValue() > 0:
                yield session.QueryInterface(IAudioSessionControl2).GetProcessId()


def _has_name(pid: int, process_name: str) -> bool:
    try:
        return psutil.Process(pid).name().lower() == process_name.lower()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False
