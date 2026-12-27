"""Выбор адреса и ограничения демоверсии без обращения к сети компьютера."""
from ipaddress import IPv4Interface
from unittest import TestCase
from unittest.mock import Mock, patch

from demo import launch


def adapter(ip, prefix=24, name="Wi-Fi"):
    return {"InterfaceAlias": name, "IPAddress": ip, "PrefixLength": prefix}


class WifiDemoTests(TestCase):
    def test_only_local_subnets_and_unique_unicast_addresses(self):
        ips = ["0.0.0.0", "127.0.0.1", "169.254.0.9", "192.168.3.0", "192.168.3.255",
               "172.32.0.9", "198.51.100.40", "192.168.3.10", "192.168.3.10", "172.20.8.9", "10.8.0.6"]
        rows = [adapter(ip) for ip in ips] + [adapter("10.2.0.8", 7), adapter("192.168.3.10", 32), {}]
        self.assertEqual([str(net.ip) for net, _ in launch.lan_options(rows)], ips[-3:])

    @patch("demo.launch.windows_interfaces")
    def test_choose_one_without_a_prompt_or_multiple_by_number(self, interfaces):
        interfaces.return_value = [adapter("192.168.8.16")]
        with patch("builtins.input", side_effect=AssertionError):
            self.assertEqual(launch.choose_lan(), IPv4Interface("192.168.8.16/24"))
        interfaces.return_value.append(adapter("10.9.4.3", 20, "Ethernet"))
        with patch("builtins.input", side_effect=["", "0", "3", "2"]), patch("builtins.print"):
            self.assertEqual(launch.choose_lan(), IPv4Interface("10.9.4.3/20"))
        interfaces.return_value = []
        with self.assertRaises(SystemExit):
            launch.choose_lan()

    @patch("demo.launch.subprocess.run")
    def test_powershell_rows_and_controlled_failure(self, run):
        run.return_value.stdout = b'[{"IPAddress":"10.90.4.5","PrefixLength":22,"InterfaceAlias":"Wi-Fi"}]'
        self.assertEqual(launch.choose_lan(), IPv4Interface("10.90.4.5/22"))
        run.side_effect = OSError("no PowerShell")
        with self.assertRaisesRegex(SystemExit, "Demo.bat"):
            launch.choose_lan()

    def test_reject_other_network_even_when_private(self):
        server = Mock(subnet=IPv4Interface("192.168.1.4/23").network)
        for address, expected in (("192.168.0.6", True), ("192.168.2.4", False), ("198.51.100.2", False)):
            self.assertEqual(launch.PhoneServer.verify_request(server, Mock(), (address, 1234)), expected)

    def test_windows_netmask_and_prefix_length_represent_the_same_adapter(self):
        ips = [adapter("192.168.10.11", "255.255.255.0"), adapter("192.168.10.11", 24)]
        self.assertEqual(launch.lan_options(ips), [(IPv4Interface("192.168.10.11/24"), "Wi-Fi")])
