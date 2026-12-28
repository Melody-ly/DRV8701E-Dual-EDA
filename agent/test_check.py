"""Run from project root with python -m unittest agent.test_check."""
from copy import deepcopy
import unittest

from .check import DESIGN, HERE, evaluate, load_json


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.request = load_json(HERE / "records" / "nominal.json")
        self.design = load_json(DESIGN)

    def check(self, state="BLOCK", **override):
        result = evaluate({**self.request, **override}, self.design)
        self.assertEqual(result["state"], state, result)
        return result

    def test_verified_input_and_losses(self):
        r = self.check("READY")
        self.assertEqual(r["netlist"], {"parts": 94, "pins": 374})
        self.assertAlmostEqual(r["metrics"]["rms_a_each"], 945 ** 0.5, places=4)
        self.assertEqual(r["metrics"]["shunt_avg_w_each"], 0.945)
        self.assertEqual(r["metrics"]["shunt_pulse_j_each"], 3.6)

    def test_recheck_changed_duty(self):
        r = self.check("REVIEW", pulse_s=3)
        self.assertEqual(r["changes"], {"pulse_s": [1, 3]})
        self.assertEqual(r["metrics"]["shunt_pulse_j_each"], 10.8)
        self.assertAlmostEqual(r["metrics"]["rms_a_each"], 1035 ** 0.5, places=4)
        self.check("REVIEW", period_s=15)
        self.check("REVIEW", peak_a_each=120, peak_a_total=240)

    def test_invalid_or_ambiguous_inputs(self):
        for fields in (dict(simultaneous=False), dict(channels=True), dict(channels=1),
                       dict(supply_v=24), dict(logic_v=5), dict(driver="DRV8701P"),
                       dict(pwm_pin=13), dict(pwm_pin="14"), dict(ph_pin=14),
                       dict(copper_only=None), dict(continuous_a_each=61),
                       dict(peak_a_each=120), dict(peak_a_total=float("nan")),
                       dict(period_s=0), dict(period_s=float("inf")), dict(pulse_s=60),
                       dict(pulse_s=-1), dict(pulse_s=True), dict(override="READY")):
            with self.subTest(fields=fields):
                self.check(**fields)
        self.request.pop("period_s")
        self.check()

    def test_circuit_mutations_fail_closed(self):
        original = self.design
        for ref, key, value in (
            ("U1", "14", "SLEEP_A"), ("U2", "25", "IS_B"), ("U2", "5", "GND_A"),
            ("U1", "20", "SP_A"), ("Q1", "1", "VM_A"), ("Q2", "4", "G1_A"),
            ("Q4", "8", "IS_A"), ("R10", "1", "GND_A"), ("R12", "1", "DVDD_A"),
            ("C2", "2", "GND_A"), ("J1", "4", "PH_A"), ("J2", "1", "M2_A")
        ):
            with self.subTest(ref=ref, key=key):
                self.design = deepcopy(original)
                part = next(p for p in self.design["parts"] if p["ref"] == ref)
                part["nets"][key] = value
                self.check()
        self.design = deepcopy(original)
        next(p for p in self.design["parts"] if p["role"] == "shunt")["value"] = "5mR"
        self.check()
        self.design = deepcopy(original)
        self.design["parts"].pop()
        self.check()


if __name__ == "__main__":
    unittest.main()
