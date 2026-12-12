import unittest
from app.printer.transports.macos import Printer, build_cmd, IDLE_STATUS


class FakeLink:
    """Answers DNP commands like a DS-RX1 running stock 02.21."""
    def __init__(self):
        self.sent, self.buf = [], b""
        self.answers = {("INFO", "FVER"): b"DS-RX1 02.10\r", ("STATUS", ""): b"0000\r",
                        ("INFO", "SERIAL_NUMBER"): b"SN123\r", ("TBL_RD", "Version"): b"CWD300\r",
                        ("MNT_RD", "COUNTER_LIFE"): b"CL0043312\r", ("INFO", "MQTY"): b"0000100\r",
                        ("INFO", "MQTY_DEFAULT"): b"0000400\r"}

    def write(self, data, timeout=0):
        self.sent.append(data)
        assert data[:2] == b"\x1bP" and len(data) >= 32
        key = (data[2:8].decode().strip(), data[8:24].decode().strip())
        body = self.answers[key]
        self.buf += b"%08d" % len(body) + body

    def read(self, n, timeout=0):
        out, self.buf = self.buf[:n], self.buf[n:]
        return out


class MacProtocol(unittest.TestCase):
    def test_framing(self):
        c = build_cmd("MNT_RD", "MEMORYDUMP32", 8)
        self.assertEqual(len(c), 32)
        self.assertEqual(c[:8], b"\x1bPMNT_RD")
        self.assertEqual(c[8:24], b"MEMORYDUMP32    ")
        self.assertEqual(c[24:], b"00000008")
        self.assertEqual(build_cmd("STATUS")[8:], b" " * 24)

    def test_info(self):
        info = Printer(FakeLink()).info()
        self.assertEqual((info["model"], info["firmware"], info["serial"], info["status"]),
                         (5, "DS-RX1 02.10", "SN123", IDLE_STATUS))
        self.assertEqual((info["counter"], info["media"], info["capacity"], info["cwd"]),
                         (43312, 100, 400, "CWD300"))
        self.assertEqual(info["edition"], "stock")

    def test_nor_range_guard(self):
        with self.assertRaises(ValueError):
            Printer(FakeLink()).read_nor(0x30000000, 4)


if __name__ == "__main__":
    unittest.main()
