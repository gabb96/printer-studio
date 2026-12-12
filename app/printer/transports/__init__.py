from .demo import DemoDevice
from .macos import MacDevice

# The application's real device is the macOS libusb transport.
NativeDevice = MacDevice
