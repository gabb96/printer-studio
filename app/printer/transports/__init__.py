import sys
from .native import NativeDevice
from .demo import DemoDevice
from .macos import MacDevice

if sys.platform == "darwin":
    NativeDevice = MacDevice  # noqa: F811 -- the DLL bridge is Windows-only
