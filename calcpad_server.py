#!/usr/bin/env python3
"""
CalcPad AI — Self-Contained Engineering Calculation Platform
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Install: pip install fastapi "uvicorn[standard]" fpdf2
Run:     python calcpad_server.py
Open:    http://localhost:8000
"""

import math
from datetime import date
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

try:
    from fpdf import FPDF
    FPDF_OK = True
except ImportError:
    FPDF_OK = False

# ═══════════════════════════════════════════════════════════════════════════════
#  ENGINEERING TEMPLATES
# ═══════════════════════════════════════════════════════════════════════════════

TEMPLATES: Dict[str, Any] = {
    "shaft_stress": {
        "name": "Shaft Stress Analysis",
        "category": "Mechanical",
        "icon": "⚙️",
        "description": "Von Mises + Modified Goodman fatigue (ASME)",
        "variables": {
            "T":    {"value": 500,    "unit": "N*m",  "label": "Torque",            "description": "Applied torque"},
            "M":    {"value": 300,    "unit": "N*m",  "label": "Bending Moment",    "description": "Applied bending moment"},
            "d":    {"value": 0.045,  "unit": "m",    "label": "Shaft Diameter",    "description": "Shaft outer diameter"},
            "S_ut": {"value": 690e6,  "unit": "Pa",   "label": "Ultimate Strength", "description": "Ultimate tensile strength"},
            "S_y":  {"value": 490e6,  "unit": "Pa",   "label": "Yield Strength",    "description": "Yield strength"},
            "S_e":  {"value": 280e6,  "unit": "Pa",   "label": "Endurance Limit",   "description": "Corrected endurance limit"},
            "K_f":  {"value": 1.85,   "unit": "-",    "label": "Kf (bending)",      "description": "Fatigue stress conc. factor"},
            "K_fs": {"value": 1.52,   "unit": "-",    "label": "Kfs (torsion)",     "description": "Fatigue stress conc. (shear)"},
        },
        "formulas": [
            {"id": "J",        "expr": "math.pi * d**4 / 32",                                        "unit": "m**4", "label": "Polar Moment of Inertia"},
            {"id": "I",        "expr": "math.pi * d**4 / 64",                                        "unit": "m**4", "label": "Area Moment of Inertia"},
            {"id": "tau",      "expr": "T * (d/2) / J",                                              "unit": "Pa",   "label": "Shear Stress (torsion)"},
            {"id": "sigma_b",  "expr": "M * (d/2) / I",                                              "unit": "Pa",   "label": "Bending Stress"},
            {"id": "sigma_vm", "expr": "math.sqrt((K_f*sigma_b)**2 + 3*(K_fs*tau)**2)",              "unit": "Pa",   "label": "Von Mises Stress"},
        ],
        "checks": [
            {"id": "SF_yield",   "expr": "S_y / sigma_vm",                              "limit": 1.5, "label": "Yield Safety Factor",   "standard": "General"},
            {"id": "SF_goodman", "expr": "1.0 / (K_f*sigma_b/S_e + K_fs*tau/S_ut)",   "limit": 1.5, "label": "Modified Goodman SF",    "standard": "ASME"},
        ],
    },
    "beam_deflection": {
        "name": "Beam Deflection",
        "category": "Structural",
        "icon": "📐",
        "description": "Simply-supported beam, central point load",
        "variables": {
            "P":     {"value": 10000,  "unit": "N",     "label": "Point Load",        "description": "Applied central point load"},
            "L":     {"value": 3.0,    "unit": "m",     "label": "Span Length",       "description": "Beam span"},
            "E":     {"value": 200e9,  "unit": "Pa",    "label": "Elastic Modulus",   "description": "E = 200 GPa for steel"},
            "I":     {"value": 5e-6,   "unit": "m**4",  "label": "Moment of Inertia", "description": "Second moment of area"},
            "c":     {"value": 0.050,  "unit": "m",     "label": "Dist. to NA",       "description": "Distance to neutral axis"},
            "ratio": {"value": 360,    "unit": "-",     "label": "L/delta Limit",     "description": "Span-to-deflection limit"},
        },
        "formulas": [
            {"id": "delta",     "expr": "P * L**3 / (48 * E * I)", "unit": "m",    "label": "Max Deflection"},
            {"id": "M_max",     "expr": "P * L / 4",               "unit": "N*m",  "label": "Max Bending Moment"},
            {"id": "sigma_max", "expr": "M_max * c / I",           "unit": "Pa",   "label": "Max Bending Stress"},
            {"id": "delta_lim", "expr": "L / ratio",               "unit": "m",    "label": "Deflection Limit"},
        ],
        "checks": [
            {"id": "defl_check", "expr": "delta_lim / delta", "limit": 1.0, "label": "Deflection <= L/360", "standard": "AISC"},
        ],
    },
    "bolt_preload": {
        "name": "Bolt Preload",
        "category": "Fasteners",
        "icon": "🔩",
        "description": "Preload from torque — K-factor method (VDI 2230)",
        "variables": {
            "T_t": {"value": 150,    "unit": "N*m",  "label": "Tightening Torque",    "description": "Applied tightening torque"},
            "d":   {"value": 0.024,  "unit": "m",    "label": "Nominal Diameter",     "description": "Bolt nominal diameter (M24)"},
            "K":   {"value": 0.20,   "unit": "-",    "label": "Nut Factor K",         "description": "0.20 = lubricated steel"},
            "A_t": {"value": 353e-6, "unit": "m**2", "label": "Tensile Stress Area",  "description": "M24 tensile stress area"},
            "S_p": {"value": 600e6,  "unit": "Pa",   "label": "Proof Strength",       "description": "Bolt proof strength"},
        },
        "formulas": [
            {"id": "F_i",      "expr": "T_t / (K * d)",       "unit": "N",  "label": "Preload Force"},
            {"id": "sigma_t",  "expr": "F_i / A_t",           "unit": "Pa", "label": "Tensile Stress"},
            {"id": "load_pct", "expr": "100 * sigma_t / S_p", "unit": "%",  "label": "% of Proof Strength"},
        ],
        "checks": [
            {"id": "proof_check", "expr": "S_p / sigma_t", "limit": 1.0, "label": "Below Proof Strength", "standard": "VDI 2230"},
        ],
    },
    "pressure_vessel": {
        "name": "Pressure Vessel",
        "category": "Pressure",
        "icon": "🫧",
        "description": "Thin-wall hoop stress + Von Mises (ASME VIII-1)",
        "variables": {
            "p":       {"value": 2e6,   "unit": "Pa", "label": "Internal Pressure", "description": "Design pressure"},
            "r_i":     {"value": 0.500, "unit": "m",  "label": "Inner Radius",      "description": "Inner radius of vessel"},
            "t":       {"value": 0.025, "unit": "m",  "label": "Wall Thickness",    "description": "Shell wall thickness"},
            "S_y":     {"value": 250e6, "unit": "Pa", "label": "Yield Strength",    "description": "Material yield strength"},
            "S_allow": {"value": 138e6, "unit": "Pa", "label": "Allowable Stress",  "description": "ASME VIII-1 allowable"},
        },
        "formulas": [
            {"id": "ratio",    "expr": "r_i / t",                                               "unit": "-",  "label": "r/t Ratio"},
            {"id": "sigma_h",  "expr": "p * r_i / t",                                          "unit": "Pa", "label": "Hoop Stress"},
            {"id": "sigma_a",  "expr": "p * r_i / (2 * t)",                                    "unit": "Pa", "label": "Axial Stress"},
            {"id": "sigma_vm", "expr": "math.sqrt(sigma_h**2 - sigma_h*sigma_a + sigma_a**2)", "unit": "Pa", "label": "Von Mises Stress"},
        ],
        "checks": [
            {"id": "thin_wall",  "expr": "ratio",            "limit": 10.0, "label": "Thin-Wall Valid (r/t >= 10)",  "standard": "ASME VIII-1"},
            {"id": "SF_yield",   "expr": "S_y / sigma_vm",   "limit": 1.5,  "label": "Yield Safety Factor",          "standard": "General"},
            {"id": "hoop_check", "expr": "S_allow / sigma_h","limit": 1.0,  "label": "ASME Allowable Stress Check",  "standard": "ASME VIII-1"},
        ],
    },
    "spring_design": {
        "name": "Helical Spring Design",
        "category": "Springs",
        "icon": "🌀",
        "description": "Spring rate + Wahl correction factor (Shigley)",
        "variables": {
            "F":    {"value": 500,   "unit": "N",   "label": "Applied Load",       "description": "Axial spring load"},
            "d_w":  {"value": 0.008, "unit": "m",   "label": "Wire Diameter",      "description": "Spring wire diameter"},
            "D_m":  {"value": 0.060, "unit": "m",   "label": "Mean Coil Diameter", "description": "Mean coil diameter"},
            "G":    {"value": 80e9,  "unit": "Pa",  "label": "Shear Modulus",      "description": "G = 80 GPa for steel"},
            "n_a":  {"value": 10,    "unit": "-",   "label": "Active Coils",       "description": "Number of active coils"},
            "S_sy": {"value": 672e6, "unit": "Pa",  "label": "Shear Yield Str.",   "description": "S_sy = 0.67*S_ut"},
        },
        "formulas": [
            {"id": "C",       "expr": "D_m / d_w",                                          "unit": "-",   "label": "Spring Index"},
            {"id": "K_w",     "expr": "(4*C - 1)/(4*C - 4) + 0.615/C",                     "unit": "-",   "label": "Wahl Correction Factor"},
            {"id": "k",       "expr": "G * d_w**4 / (8 * D_m**3 * n_a)",                   "unit": "N/m", "label": "Spring Rate"},
            {"id": "delta_s", "expr": "F / k",                                               "unit": "m",   "label": "Deflection"},
            {"id": "tau_max", "expr": "K_w * 8 * F * D_m / (math.pi * d_w**3)",            "unit": "Pa",  "label": "Max Shear Stress"},
        ],
        "checks": [
            {"id": "spring_idx", "expr": "C",             "limit": 4.0, "label": "Spring Index >= 4",   "standard": "Shigley"},
            {"id": "SF_shear",   "expr": "S_sy / tau_max","limit": 1.2, "label": "Shear Safety Factor", "standard": "Shigley"},
        ],
    },
    "pipe_flow": {
        "name": "Pipe Flow (Darcy-Weisbach)",
        "category": "Fluid",
        "icon": "💧",
        "description": "Pressure drop via Swamee-Jain friction factor",
        "variables": {
            "Q":   {"value": 0.010,    "unit": "m**3/s",  "label": "Flow Rate",       "description": "Volumetric flow rate"},
            "D":   {"value": 0.050,    "unit": "m",       "label": "Pipe Diameter",   "description": "Internal pipe diameter"},
            "L":   {"value": 100,      "unit": "m",       "label": "Pipe Length",     "description": "Total pipe length"},
            "rho": {"value": 1000,     "unit": "kg/m**3", "label": "Fluid Density",   "description": "Water = 1000 kg/m3"},
            "mu":  {"value": 0.001,    "unit": "Pa*s",    "label": "Viscosity",       "description": "Water = 0.001 Pa*s"},
            "eps": {"value": 0.000046, "unit": "m",       "label": "Roughness",       "description": "Commercial steel"},
        },
        "formulas": [
            {"id": "A_p",  "expr": "math.pi * D**2 / 4",                                       "unit": "m**2", "label": "Pipe Area"},
            {"id": "v",    "expr": "Q / A_p",                                                   "unit": "m/s",  "label": "Flow Velocity"},
            {"id": "Re",   "expr": "rho * v * D / mu",                                         "unit": "-",    "label": "Reynolds Number"},
            {"id": "f",    "expr": "0.25 / (math.log10(eps/(3.7*D) + 5.74/Re**0.9))**2",      "unit": "-",    "label": "Friction Factor (Swamee-Jain)"},
            {"id": "dP",   "expr": "f * (L/D) * rho * v**2 / 2",                              "unit": "Pa",   "label": "Pressure Drop"},
            {"id": "dP_m", "expr": "dP / (rho * 9.81)",                                        "unit": "m",    "label": "Head Loss"},
        ],
        "checks": [
            {"id": "turbulent", "expr": "Re", "limit": 4000.0, "label": "Turbulent Flow (Re >= 4000)", "standard": "Moody"},
        ],
    },
    "heat_conduction": {
        "name": "Heat Conduction + Convection",
        "category": "Thermal",
        "icon": "🌡️",
        "description": "Series thermal resistance: conduction + convection",
        "variables": {
            "dT":   {"value": 175,  "unit": "K",         "label": "Temperature Diff.",   "description": "Hot side minus ambient"},
            "L_w":  {"value": 0.050,"unit": "m",         "label": "Wall Thickness",      "description": "Slab/wall thickness"},
            "k_th": {"value": 50,   "unit": "W/(m*K)",   "label": "Thermal Conductivity","description": "Steel = 50 W/(m*K)"},
            "A_th": {"value": 1.0,  "unit": "m**2",      "label": "Area",                "description": "Heat transfer area"},
            "h_c":  {"value": 25,   "unit": "W/(m**2*K)","label": "Convection Coeff.",   "description": "Natural conv. 5-25 W/m2K"},
        },
        "formulas": [
            {"id": "R_cond","expr": "L_w / (k_th * A_th)",  "unit": "K/W",   "label": "Conduction Resistance"},
            {"id": "R_conv","expr": "1 / (h_c * A_th)",     "unit": "K/W",   "label": "Convection Resistance"},
            {"id": "R_tot", "expr": "R_cond + R_conv",       "unit": "K/W",   "label": "Total Thermal Resistance"},
            {"id": "Q_dot", "expr": "dT / R_tot",            "unit": "W",     "label": "Heat Transfer Rate"},
            {"id": "q_flux","expr": "Q_dot / A_th",          "unit": "W/m**2","label": "Heat Flux"},
        ],
        "checks": [
            {"id": "q_pos", "expr": "Q_dot", "limit": 0.0, "label": "Positive Heat Flow", "standard": "Physics"},
        ],
    },
    "weld_joint": {
        "name": "Weld Joint Strength",
        "category": "Connections",
        "icon": "🔥",
        "description": "Fillet weld strength per AISC LRFD",
        "variables": {
            "F":    {"value": 50000, "unit": "N",   "label": "Applied Force",       "description": "Total force on weld group"},
            "theta":{"value": 0.0,   "unit": "-",   "label": "Load Angle (rad)",    "description": "0 = pure shear, pi/2 = normal"},
            "t_w":  {"value": 0.006, "unit": "m",   "label": "Weld Throat",         "description": "Effective throat (0.707 x leg)"},
            "L_w":  {"value": 0.200, "unit": "m",   "label": "Weld Length",         "description": "Effective weld length"},
            "F_uw": {"value": 480e6, "unit": "Pa",  "label": "Electrode Strength",  "description": "E70xx = 480 MPa"},
            "phi":  {"value": 0.75,  "unit": "-",   "label": "Resistance Factor",   "description": "AISC LRFD phi = 0.75"},
        },
        "formulas": [
            {"id": "A_w",      "expr": "t_w * L_w",                                          "unit": "m**2","label": "Weld Area"},
            {"id": "tau_w",    "expr": "F * math.cos(theta) / A_w",                          "unit": "Pa",  "label": "Shear Stress"},
            {"id": "sigma_w",  "expr": "F * math.sin(theta) / A_w",                          "unit": "Pa",  "label": "Normal Stress"},
            {"id": "sigma_eq", "expr": "math.sqrt(sigma_w**2 + tau_w**2)",                   "unit": "Pa",  "label": "Equivalent Stress"},
            {"id": "phi_Rn",   "expr": "phi * 0.6 * F_uw",                                  "unit": "Pa",  "label": "Design Strength phiRn"},
        ],
        "checks": [
            {"id": "weld_check", "expr": "phi * 0.6 * F_uw / sigma_eq", "limit": 1.0, "label": "AISC LRFD Weld Check", "standard": "AISC"},
        ],
    },
}

# ═══════════════════════════════════════════════════════════════════════════════
#  CALCULATOR ENGINE
# ═══════════════════════════════════════════════════════════════════════════════

class Calculator:
    """Evaluates engineering formulas with a math-safe context."""

    SAFE_BUILTINS: Dict[str, Any] = {
        "math": math,
        "pi": math.pi,
        "e": math.e,
        "sqrt": math.sqrt,
        "log": math.log,
        "log10": math.log10,
        "exp": math.exp,
        "sin": math.sin,
        "cos": math.cos,
        "tan": math.tan,
        "asin": math.asin,
        "acos": math.acos,
        "atan": math.atan,
        "atan2": math.atan2,
        "abs": abs,
        "pow": pow,
        "min": min,
        "max": max,
    }

    def _context(self, variables: Dict[str, Any]) -> Dict[str, Any]:
        ctx = dict(self.SAFE_BUILTINS)
        for name, var in variables.items():
            ctx[name] = float(var["value"]) if isinstance(var, dict) else float(var)
        return ctx

    def evaluate(self, variables: Dict[str, Any], expression: str) -> float:
        ctx = self._context(variables)
        try:
            result = eval(expression, {"__builtins__": {}}, ctx)  # noqa: S307
            return float(result)
        except Exception as exc:
            raise ValueError(f"Error in '{expression}': {exc}") from exc

    def _fmt(self, value: float, unit: str) -> str:
        """Human-readable value + unit string with SI scaling."""
        if unit in ("-", "", "dimensionless", "%"):
            suffix = " %" if unit == "%" else ""
            return f"{value:.4g}{suffix}"
        abs_v = abs(value)
        if unit == "Pa":
            if abs_v >= 1e9:  return f"{value/1e9:.4g} GPa"
            if abs_v >= 1e6:  return f"{value/1e6:.4g} MPa"
            if abs_v >= 1e3:  return f"{value/1e3:.4g} kPa"
        if unit in ("N*m", "N·m"):
            if abs_v >= 1e3:  return f"{value/1e3:.4g} kN·m"
        if unit == "N":
            if abs_v >= 1e3:  return f"{value/1e3:.4g} kN"
        if unit == "m":
            if abs_v < 0.001: return f"{value*1e6:.4g} µm"
            if abs_v < 1.0:   return f"{value*1e3:.4g} mm"
        if unit in ("m**4", "m⁴"):
            return f"{value*1e6:.4g} cm⁴"
        if unit in ("m**2", "m²"):
            if abs_v < 1e-3:  return f"{value*1e6:.4g} mm²"
        if unit == "N/m":
            if abs_v >= 1e3:  return f"{value/1e3:.4g} kN/m"
        if unit == "W":
            if abs_v >= 1e3:  return f"{value/1e3:.4g} kW"
        return f"{value:.4g} {unit}"

    def run_template(self, template_id: str, user_vars: Dict[str, Any]) -> Dict[str, Any]:
        if template_id not in TEMPLATES:
            raise ValueError(f"Unknown template: {template_id!r}")
        tpl = TEMPLATES[template_id]

        # Merge defaults + user overrides
        merged: Dict[str, Any] = {}
        for name, var in tpl["variables"].items():
            merged[name] = dict(var)
        for name, uvar in user_vars.items():
            if name in merged:
                try:
                    merged[name]["value"] = float(uvar.get("value", merged[name]["value"]))
                except (TypeError, ValueError):
                    pass

        # Computed accumulator (feeds later formulas)
        computed: Dict[str, Any] = dict(merged)
        results: List[Dict[str, Any]] = []

        for formula in tpl["formulas"]:
            try:
                val = self.evaluate(computed, formula["expr"])
                computed[formula["id"]] = {"value": val, "unit": formula["unit"], "label": formula["label"]}
                results.append({
                    "id":      formula["id"],
                    "label":   formula["label"],
                    "value":   val,
                    "unit":    formula["unit"],
                    "display": self._fmt(val, formula["unit"]),
                })
            except Exception as exc:
                results.append({
                    "id": formula["id"], "label": formula["label"],
                    "value": None, "unit": formula["unit"],
                    "display": f"ERROR: {exc}",
                })

        checks: List[Dict[str, Any]] = []
        all_passed = True
        for chk in tpl["checks"]:
            try:
                val = self.evaluate(computed, chk["expr"])
                passed = val >= chk["limit"]
                if not passed:
                    all_passed = False
                checks.append({
                    "id":       chk["id"],
                    "label":    chk["label"],
                    "standard": chk.get("standard", ""),
                    "value":    val,
                    "limit":    chk["limit"],
                    "passed":   passed,
                    "display":  f"{val:.3f} {'≥' if passed else '<'} {chk['limit']}",
                })
            except Exception as exc:
                all_passed = False
                checks.append({
                    "id": chk["id"], "label": chk["label"],
                    "standard": chk.get("standard", ""),
                    "value": None, "limit": chk["limit"], "passed": False,
                    "display": f"ERROR: {exc}",
                })

        return {
            "template_id": template_id,
            "results":     results,
            "checks":      checks,
            "all_passed":  all_passed,
        }


CALC = Calculator()

# ═══════════════════════════════════════════════════════════════════════════════
#  AI ENGINE  (keyword matching → template suggestion)
# ═══════════════════════════════════════════════════════════════════════════════

_KEYWORDS: Dict[str, List[str]] = {
    "shaft_stress":    ["shaft", "torque", "torsion", "von mises", "goodman", "fatigue", "bending moment", "rotating", "axle"],
    "beam_deflection": ["beam", "deflect", "simply supported", "point load", "midspan", "span", "flexur", "cantilever"],
    "bolt_preload":    ["bolt", "screw", "fastener", "preload", "torque coefficient", "nut factor", "proof strength", "tightening"],
    "pressure_vessel": ["pressure vessel", "hoop", "vessel", "tank", "cylinder", "asme viii", "thin wall", "internal pressure"],
    "spring_design":   ["spring", "coil", "wahl", "spring rate", "stiffness", "wire diameter", "helical", "compression spring"],
    "pipe_flow":       ["pipe", "flow", "pressure drop", "darcy", "weisbach", "friction factor", "reynolds", "fluid", "water", "head loss"],
    "heat_conduction": ["heat", "thermal", "conduction", "convection", "temperature", "resistance", "conductivity", "heat transfer"],
    "weld_joint":      ["weld", "fillet", "joint", "electrode", "aisc", "throat", "weld strength", "lrfd", "fusion"],
}

_RESPONSES: Dict[str, str] = {
    "shaft_stress":    "Shaft Stress template loaded. Uses Von Mises criterion + Modified Goodman fatigue (ASME). Adjust T, M, and d for your shaft geometry.",
    "beam_deflection": "Beam Deflection loaded. Simply-supported beam with central point load. Update P (force), L (span), and section properties I and c.",
    "bolt_preload":    "Bolt Preload loaded. K-factor torque method per VDI 2230. Set T_t (torque), d (diameter), and K (nut factor — 0.20 for lubricated steel).",
    "pressure_vessel": "Pressure Vessel loaded. ASME VIII-1 thin-wall equations. Set p (pressure), r_i (inner radius), t (wall thickness), and S_allow (allowable stress).",
    "spring_design":   "Helical Spring Design loaded. Wahl correction factor for curvature/shear. Set F (load), d_w (wire dia), D_m (coil dia), and n_a (active coils).",
    "pipe_flow":       "Pipe Flow loaded. Darcy-Weisbach + Swamee-Jain friction factor. Update Q, D, L, and fluid properties (rho, mu, eps).",
    "heat_conduction": "Heat Conduction + Convection loaded. Series resistance model. Set dT, wall properties (L_w, k_th), area A_th, and convection coeff h_c.",
    "weld_joint":      "Weld Joint loaded per AISC LRFD. Set F (force), weld geometry (t_w throat, L_w length), electrode strength F_uw, and phi.",
}


class AIEngine:
    def generate(self, description: str) -> Dict[str, Any]:
        desc = description.lower()
        scores = {tid: sum(1 for kw in kws if kw in desc) for tid, kws in _KEYWORDS.items()}
        best = max(scores, key=scores.get)
        if scores[best] == 0:
            best = "shaft_stress"
            msg = ("I couldn't match a specific template. Loading Shaft Stress as a starting point. "
                   "Try describing your calc more specifically, e.g. 'pipe pressure drop' or 'bolt torque'.")
        else:
            msg = _RESPONSES[best]
        return {"template_id": best, "message": msg}


AI = AIEngine()

# ═══════════════════════════════════════════════════════════════════════════════
#  PDF GENERATOR
# ═══════════════════════════════════════════════════════════════════════════════

def _pdf_section(pdf: "FPDF", title: str) -> None:
    pdf.set_fill_color(15, 15, 40)
    pdf.set_text_color(34, 211, 238)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 8, title, new_x="LMARGIN", new_y="NEXT", fill=True)
    pdf.set_text_color(0, 0, 0)
    pdf.ln(1)


def _pdf_table_row(pdf: "FPDF", cells: List[str], widths: List[int],
                   bold: bool = False, fill: bool = False,
                   fill_color: tuple = (230, 235, 245)) -> None:
    if fill:
        pdf.set_fill_color(*fill_color)
    pdf.set_font("Helvetica", "B" if bold else "", 9)
    for i, cell in enumerate(cells):
        pdf.cell(widths[i], 7, str(cell), border=1, fill=fill)
    pdf.ln()


def generate_pdf(data: Dict[str, Any]) -> bytes:
    if not FPDF_OK:
        raise RuntimeError("fpdf2 not installed — run: pip install fpdf2")

    class CalcPDF(FPDF):
        def header(self) -> None:
            self.set_fill_color(8, 8, 30)
            self.rect(0, 0, 210, 24, style="F")
            self.set_font("Helvetica", "B", 14)
            self.set_text_color(34, 211, 238)
            self.set_xy(10, 5)
            self.cell(130, 8, "CalcPad AI  —  Engineering Calculation Sheet")
            self.set_font("Helvetica", "", 8)
            self.set_text_color(200, 200, 215)
            self.set_xy(140, 5)
            self.cell(60, 5, f"Project: {data.get('project', 'Untitled')}", new_x="LMARGIN", new_y="NEXT")
            self.set_xy(140, 10)
            self.cell(60, 5, f"By: {data.get('author', '')}  |  {data.get('date', str(date.today()))}")
            self.ln(8)

        def footer(self) -> None:
            self.set_y(-12)
            self.set_font("Helvetica", "I", 8)
            self.set_text_color(160, 160, 180)
            self.cell(0, 10, f"Page {self.page_no()}  —  Generated by CalcPad AI", align="C")

    pdf = CalcPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # Title
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(10, 10, 40)
    pdf.cell(0, 10, data.get("title", "Engineering Calculation"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(100, 100, 130)
    pdf.cell(0, 6, data.get("description", ""), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    # 1 — Given Variables
    _pdf_section(pdf, "1.  Given Parameters")
    cw = [45, 45, 30, 70]
    _pdf_table_row(pdf, ["Symbol", "Value", "Unit", "Description"], cw, bold=True, fill=True)
    for sym, var in (data.get("variables") or {}).items():
        if isinstance(var, dict):
            _pdf_table_row(pdf, [sym, str(var.get("value", "")), var.get("unit", ""), var.get("label", var.get("description", ""))], cw)
    pdf.ln(4)

    # 2 — Calculated Results
    _pdf_section(pdf, "2.  Calculated Results")
    cw2 = [70, 55, 30, 35]
    _pdf_table_row(pdf, ["Parameter", "Value", "Unit", "ID"], cw2, bold=True, fill=True)
    for r in (data.get("results") or []):
        _pdf_table_row(pdf, [r.get("label", ""), r.get("display", ""), r.get("unit", ""), r.get("id", "")], cw2)
    pdf.ln(4)

    # 3 — Safety Checks
    _pdf_section(pdf, "3.  Safety Checks")
    cw3 = [65, 35, 20, 30, 40]
    _pdf_table_row(pdf, ["Check", "Value vs Limit", "Limit", "Standard", "Status"], cw3, bold=True, fill=True)
    for ch in (data.get("checks") or []):
        passed = ch.get("passed", False)
        cells = [ch.get("label", ""), ch.get("display", ""), str(ch.get("limit", "")), ch.get("standard", ""), ""]
        for i, cell in enumerate(cells[:-1]):
            pdf.set_font("Helvetica", "", 9)
            pdf.set_text_color(0, 0, 0)
            pdf.cell(cw3[i], 7, cell, border=1)
        # Status cell
        pdf.set_fill_color(34, 197, 94) if passed else pdf.set_fill_color(239, 68, 68)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(cw3[4], 7, "PASS" if passed else "FAIL", border=1, fill=True)
        pdf.ln()

    return bytes(pdf.output())


# ═══════════════════════════════════════════════════════════════════════════════
#  HTML FRONTEND  (Blueprint Intelligence design)
# ═══════════════════════════════════════════════════════════════════════════════

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CalcPad AI — Free AI-Powered Engineering Calculation Platform</title>
<meta name="description" content="CalcPad AI: free web-based engineering calculator with 8 templates — shaft stress (Von Mises), beam deflection, pressure vessel (ASME VIII-1), pipe flow (Darcy-Weisbach), bolt preload, spring design, heat transfer, weld joints. AI template selection. PDF export.">
<meta name="keywords" content="engineering calculator, shaft stress calculator, Von Mises stress, beam deflection, pressure vessel ASME, pipe flow calculator, Darcy-Weisbach, bolt preload, helical spring, weld joint AISC, mechanical engineering, free online calculator">
<meta name="author" content="CalcPad AI">
<meta name="robots" content="index, follow">
<meta name="theme-color" content="#08080d">
<!-- Open Graph -->
<meta property="og:type" content="website">
<meta property="og:title" content="CalcPad AI — Free Engineering Calculation Platform">
<meta property="og:description" content="8 validated mechanical engineering templates with AI-powered template selection. Von Mises, ASME VIII-1, Darcy-Weisbach, AISC LRFD. Safety checks + PDF export. 100% free.">
<meta property="og:site_name" content="CalcPad AI">
<!-- Twitter -->
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="CalcPad AI — Free Engineering Calculator">
<meta name="twitter:description" content="AI-powered engineering calc sheets. 8 templates: shaft stress, beam deflection, pressure vessel, pipe flow & more. Safety checks per ASME, AISC, VDI 2230. Free.">
<!-- Structured Data -->
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  "name": "CalcPad AI",
  "description": "AI-powered engineering calculation platform with 8 mechanical engineering templates, automatic safety checks, and PDF export.",
  "applicationCategory": "EngineeringApplication",
  "operatingSystem": "Web Browser",
  "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
  "featureList": [
    "Shaft stress analysis with Von Mises criterion and Modified Goodman fatigue",
    "Beam deflection for simply-supported spans",
    "Pressure vessel design per ASME VIII-1",
    "Pipe flow using Darcy-Weisbach and Swamee-Jain",
    "Helical spring design with Wahl correction factor",
    "Bolt preload via K-factor method (VDI 2230)",
    "Heat conduction and convection thermal resistance",
    "Weld joint strength per AISC LRFD"
  ]
}
</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=IBM+Plex+Mono:wght@400;500&family=Outfit:wght@300;400;500;600&display=swap" rel="stylesheet">
<style>
:root{--bg:#08080d;--surf:#0f0f1a;--surf2:#151525;--surf3:#1a1a30;--border:rgba(34,211,238,.14);--cyan:#22d3ee;--cyan-dim:rgba(34,211,238,.08);--amber:#fbbf24;--text:#e2e8f0;--muted:#64748b;--green:#22c55e;--red:#ef4444;--radius:8px;}
*{box-sizing:border-box;margin:0;padding:0;}
html{scroll-behavior:smooth;}
body{background:var(--bg);color:var(--text);font-family:'Outfit',sans-serif;font-size:14px;overflow-x:hidden;}
body::before{content:'';position:fixed;inset:0;background-image:linear-gradient(rgba(34,211,238,.035) 1px,transparent 1px),linear-gradient(90deg,rgba(34,211,238,.035) 1px,transparent 1px);background-size:40px 40px;pointer-events:none;z-index:0;}
a{color:var(--cyan);text-decoration:none;}
button{cursor:pointer;border:none;font-family:'Outfit',sans-serif;}
input,select,textarea{font-family:'Outfit',sans-serif;}
::-webkit-scrollbar{width:6px;height:6px;}
::-webkit-scrollbar-track{background:var(--surf);}
::-webkit-scrollbar-thumb{background:var(--surf3);border-radius:3px;}

/* ── LANDING ─────────────────────────────────────────────────────────────── */
#landing{position:relative;z-index:1;min-height:100vh;}

.nav{display:flex;align-items:center;justify-content:space-between;padding:16px 48px;border-bottom:1px solid var(--border);position:sticky;top:0;z-index:50;background:rgba(8,8,13,.9);backdrop-filter:blur(20px);}
.nav-logo{font-family:'Syne',sans-serif;font-size:20px;font-weight:800;background:linear-gradient(90deg,var(--cyan),#7dd3fc);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;letter-spacing:-.5px;}
.nav-right{display:flex;align-items:center;gap:16px;}
.nav-link{color:var(--muted);font-size:14px;transition:color .2s;}
.nav-link:hover{color:var(--text);}
.nav-launch{background:var(--cyan);color:#000;padding:9px 22px;border-radius:var(--radius);font-weight:700;font-size:14px;transition:opacity .2s,transform .15s;letter-spacing:.2px;}
.nav-launch:hover{opacity:.9;transform:translateY(-1px);}

.hero{max-width:900px;margin:0 auto;padding:110px 24px 70px;text-align:center;position:relative;}
.hero::before{content:'';position:absolute;top:50%;left:50%;transform:translate(-50%,-60%);width:600px;height:400px;background:radial-gradient(ellipse,rgba(34,211,238,.08) 0%,transparent 70%);pointer-events:none;}
.hero-badge{display:inline-flex;align-items:center;gap:8px;background:var(--cyan-dim);border:1px solid rgba(34,211,238,.25);border-radius:99px;padding:6px 16px;font-size:12px;color:var(--cyan);font-family:'IBM Plex Mono',monospace;margin-bottom:30px;position:relative;}
.hero-badge::before{content:'';width:6px;height:6px;border-radius:50%;background:var(--cyan);animation:pulse 2s infinite;flex-shrink:0;}
@keyframes pulse{0%,100%{opacity:1;}50%{opacity:.3;}}
.hero h1{font-family:'Syne',sans-serif;font-size:clamp(38px,6vw,68px);font-weight:800;line-height:1.06;letter-spacing:-2.5px;margin-bottom:22px;position:relative;}
.hero h1 .c{color:var(--cyan);}
.hero h1 .a{color:var(--amber);}
.hero-sub{font-size:18px;color:var(--muted);max-width:540px;margin:0 auto 44px;line-height:1.65;position:relative;}
.hero-actions{display:flex;align-items:center;justify-content:center;gap:16px;flex-wrap:wrap;position:relative;}
.hero-cta{display:inline-flex;align-items:center;gap:10px;background:var(--cyan);color:#000;padding:15px 36px;border-radius:var(--radius);font-size:16px;font-weight:700;transition:transform .2s,box-shadow .2s;box-shadow:0 0 36px rgba(34,211,238,.3);}
.hero-cta:hover{transform:translateY(-2px);box-shadow:0 8px 48px rgba(34,211,238,.45);}
.hero-secondary{color:var(--muted);font-size:14px;display:flex;align-items:center;gap:6px;}
.hero-secondary::before{content:'';width:20px;height:1px;background:var(--border);}

.stats{display:flex;justify-content:center;gap:0;padding:48px;flex-wrap:wrap;border-top:1px solid var(--border);border-bottom:1px solid var(--border);background:linear-gradient(180deg,rgba(34,211,238,.02),transparent);}
.stat{text-align:center;padding:0 40px;border-right:1px solid var(--border);}
.stat:last-child{border-right:none;}
.stat-num{font-family:'Syne',sans-serif;font-size:38px;font-weight:800;color:var(--cyan);line-height:1;}
.stat-label{font-size:12px;color:var(--muted);margin-top:6px;text-transform:uppercase;letter-spacing:.8px;}

.features{max-width:1100px;margin:0 auto;padding:80px 24px;}
.section-head{text-align:center;margin-bottom:52px;}
.section-head h2{font-family:'Syne',sans-serif;font-size:34px;font-weight:800;letter-spacing:-1.2px;margin-bottom:10px;}
.section-head p{color:var(--muted);font-size:15px;max-width:480px;margin:0 auto;line-height:1.6;}
.feat-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:20px;}
.feat-card{background:var(--surf);border:1px solid var(--border);border-radius:12px;padding:28px;transition:border-color .3s,transform .3s,box-shadow .3s;position:relative;overflow:hidden;}
.feat-card::after{content:'';position:absolute;inset:0;background:linear-gradient(135deg,rgba(34,211,238,.03),transparent);opacity:0;transition:opacity .3s;}
.feat-card:hover{border-color:rgba(34,211,238,.4);transform:translateY(-4px);box-shadow:0 16px 40px rgba(0,0,0,.4);}
.feat-card:hover::after{opacity:1;}
.feat-icon{font-size:30px;margin-bottom:16px;display:block;}
.feat-card h3{font-family:'Syne',sans-serif;font-size:17px;font-weight:700;margin-bottom:10px;}
.feat-card p{color:var(--muted);font-size:13px;line-height:1.65;}

.templates-preview{max-width:1100px;margin:0 auto;padding:0 24px 80px;}
.tpl-chips{display:flex;flex-wrap:wrap;gap:10px;justify-content:center;}
.tpl-chip{background:var(--surf2);border:1px solid var(--border);border-radius:99px;padding:9px 20px;font-size:13px;color:var(--text);display:flex;align-items:center;gap:8px;cursor:pointer;transition:border-color .2s,color .2s,background .2s;}
.tpl-chip:hover{border-color:rgba(34,211,238,.35);color:var(--cyan);background:var(--cyan-dim);}

.pricing{max-width:960px;margin:0 auto;padding:80px 24px;}
.price-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:20px;}
.price-card{background:var(--surf);border:1px solid var(--border);border-radius:12px;padding:32px;text-align:center;transition:transform .2s;}
.price-card:hover{transform:translateY(-2px);}
.price-card.featured{border-color:rgba(34,211,238,.4);box-shadow:0 0 48px rgba(34,211,238,.1),0 0 0 1px rgba(34,211,238,.15);}
.price-tier{font-size:11px;text-transform:uppercase;letter-spacing:1.2px;color:var(--muted);margin-bottom:10px;font-family:'IBM Plex Mono',monospace;}
.price-amount{font-family:'Syne',sans-serif;font-size:44px;font-weight:800;color:var(--text);line-height:1;}
.price-amount sup{font-size:22px;vertical-align:super;}
.price-period{font-size:12px;color:var(--muted);margin-top:4px;}
.price-btn{display:block;margin:24px auto 0;padding:11px 24px;border-radius:var(--radius);font-weight:700;font-size:14px;width:100%;transition:opacity .2s,transform .15s;}
.price-btn:hover:not([disabled]){opacity:.85;transform:translateY(-1px);}
.price-btn.outline{background:transparent;border:1px solid var(--border);color:var(--text);}
.price-btn.fill{background:var(--cyan);color:#000;}
.price-feat{margin-top:24px;text-align:left;}
.price-feat li{list-style:none;padding:6px 0;font-size:13px;color:var(--muted);border-bottom:1px solid rgba(34,211,238,.06);}
.price-feat li::before{content:'✓  ';color:var(--cyan);font-weight:700;}
.price-feat li:last-child{border-bottom:none;}

.lnd-footer{text-align:center;padding:48px 24px;border-top:1px solid var(--border);color:var(--muted);font-size:13px;line-height:2;}
@media(max-width:768px){
  .nav{padding:14px 20px;}
  .hero{padding:80px 20px 50px;}
  .stat{padding:16px 20px;border-right:none;border-bottom:1px solid var(--border);}
  .stat:last-child{border-bottom:none;}
  .price-grid{grid-template-columns:1fr;}
  .features,.templates-preview,.pricing{padding-left:16px;padding-right:16px;}
}

/* ── APP VIEW ─────────────────────────────────────────────────────────────── */
#app{display:none;position:fixed;inset:0;z-index:100;background:var(--bg);flex-direction:column;}
#app.visible{display:flex;}

.app-header{display:flex;align-items:center;gap:12px;padding:0 16px;height:52px;border-bottom:1px solid var(--border);background:var(--surf);flex-shrink:0;}
.app-logo{font-family:'Syne',sans-serif;font-weight:800;font-size:16px;color:var(--cyan);white-space:nowrap;}
.app-logo span{color:var(--amber);}
.app-title-input{flex:1;background:var(--surf2);border:1px solid var(--border);border-radius:6px;padding:6px 12px;color:var(--text);font-size:14px;max-width:380px;}
.app-title-input:focus{outline:none;border-color:var(--cyan);}
.hdr-btn{padding:7px 14px;border-radius:6px;font-size:13px;font-weight:600;transition:opacity .2s;}
.hdr-btn.ghost{background:transparent;border:1px solid var(--border);color:var(--muted);}
.hdr-btn.ghost:hover{border-color:var(--cyan);color:var(--cyan);}
.hdr-btn.run{background:var(--cyan);color:#000;}
.hdr-btn.run:hover{opacity:.85;}
.hdr-btn.pdf{background:var(--amber);color:#000;}
.hdr-btn.pdf:hover{opacity:.85;}
.hdr-sep{width:1px;height:22px;background:var(--border);}

/* Critical: min-height:0 allows flex children to scroll when content overflows */
.app-body{display:flex;flex:1;overflow:hidden;min-height:0;}

/* Sidebar */
.sidebar{width:210px;flex-shrink:0;border-right:1px solid var(--border);background:var(--surf);overflow-y:auto;display:flex;flex-direction:column;min-height:0;}
.sb-head{padding:12px 14px;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.8px;color:var(--muted);border-bottom:1px solid var(--border);flex-shrink:0;}
.sb-item{display:flex;align-items:center;gap:10px;padding:10px 14px;cursor:pointer;border-bottom:1px solid rgba(34,211,238,.06);transition:background .15s,border-left-color .15s;font-size:13px;border-left:3px solid transparent;}
.sb-item:hover{background:var(--surf2);border-left-color:rgba(34,211,238,.3);}
.sb-item.active{background:var(--cyan-dim);border-left-color:var(--cyan);color:var(--cyan);}
.sb-item-icon{font-size:16px;flex-shrink:0;}
.sb-item-name{font-weight:500;line-height:1.2;}
.sb-item-cat{font-size:10px;color:var(--muted);}

/* Main editor */
.editor{flex:1;overflow-y:auto;overflow-x:hidden;padding:20px 24px;display:flex;flex-direction:column;gap:18px;min-height:0;}
.block{background:var(--surf);border:1px solid var(--border);border-radius:10px;overflow:hidden;box-shadow:0 2px 12px rgba(0,0,0,.3);transition:box-shadow .2s;}
.block:hover{box-shadow:0 4px 20px rgba(0,0,0,.4);}
.block-head{display:flex;align-items:center;justify-content:space-between;padding:10px 16px;border-bottom:1px solid var(--border);background:linear-gradient(135deg,var(--surf2),rgba(34,211,238,.03));}
.block-title{font-family:'Syne',sans-serif;font-size:14px;font-weight:700;display:flex;align-items:center;gap:8px;}
.block-tag{font-size:10px;font-family:'IBM Plex Mono',monospace;background:var(--cyan-dim);color:var(--cyan);border:1px solid rgba(34,211,238,.25);border-radius:4px;padding:2px 8px;letter-spacing:.3px;}

table.calc-table{width:100%;border-collapse:collapse;}
table.calc-table th{text-align:left;padding:9px 14px;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);border-bottom:1px solid var(--border);background:rgba(0,0,0,.25);}
table.calc-table td{padding:8px 14px;border-bottom:1px solid rgba(34,211,238,.05);font-size:13px;vertical-align:middle;}
table.calc-table tr:last-child td{border-bottom:none;}
table.calc-table tr:nth-child(even) td{background:rgba(255,255,255,.015);}
table.calc-table tr:hover td{background:rgba(34,211,238,.04);}

.var-sym{font-family:'IBM Plex Mono',monospace;font-size:13px;color:var(--cyan);font-weight:500;}
.var-input{background:var(--surf3);border:1px solid var(--border);border-radius:5px;padding:6px 10px;color:var(--text);font-family:'IBM Plex Mono',monospace;font-size:13px;width:140px;text-align:right;transition:border-color .15s,box-shadow .15s;}
.var-input:focus{outline:none;border-color:var(--cyan);box-shadow:0 0 0 3px rgba(34,211,238,.1);}
.var-unit{font-family:'IBM Plex Mono',monospace;font-size:12px;color:var(--amber);opacity:.85;}
.result-val{font-family:'IBM Plex Mono',monospace;font-size:13px;color:var(--text);font-weight:500;}
.result-val.highlight{color:var(--cyan);}
.result-val.error{color:var(--red);}

.check-badge{display:inline-flex;align-items:center;gap:5px;padding:4px 12px;border-radius:99px;font-size:11px;font-weight:700;font-family:'IBM Plex Mono',monospace;letter-spacing:.3px;}
.check-badge.pass{background:rgba(34,197,94,.12);color:var(--green);border:1px solid rgba(34,197,94,.3);}
.check-badge.fail{background:rgba(239,68,68,.12);color:var(--red);border:1px solid rgba(239,68,68,.3);}

.empty-state{padding:64px 48px;text-align:center;color:var(--muted);}
.empty-state .es-icon{font-size:52px;margin-bottom:16px;display:block;filter:grayscale(.3);}
.empty-state h3{font-family:'Syne',sans-serif;font-size:20px;color:var(--text);margin-bottom:10px;}
.empty-state p{font-size:13px;line-height:1.7;max-width:300px;margin:0 auto 20px;}
.empty-state .es-arrow{color:var(--cyan);font-size:12px;font-family:'IBM Plex Mono',monospace;}

/* AI Panel */
.ai-panel{width:268px;flex-shrink:0;border-left:1px solid var(--border);background:var(--surf);display:flex;flex-direction:column;min-height:0;}
.ai-head{padding:12px 14px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:8px;flex-shrink:0;background:linear-gradient(135deg,var(--surf2),rgba(34,211,238,.03));}
.ai-dot{width:8px;height:8px;border-radius:50%;background:var(--cyan);animation:pulse 2s infinite;flex-shrink:0;}
.ai-title{font-family:'Syne',sans-serif;font-weight:700;font-size:13px;}
.ai-title span{font-size:10px;font-family:'IBM Plex Mono',monospace;color:var(--muted);margin-left:4px;}
.ai-msgs{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:10px;min-height:0;}
.msg{padding:10px 12px;border-radius:8px;font-size:13px;line-height:1.55;}
.msg.ai{background:var(--surf2);border:1px solid var(--border);}
.msg.user{background:var(--cyan-dim);border:1px solid rgba(34,211,238,.2);text-align:right;}
.msg.system{color:var(--muted);font-size:11px;text-align:center;padding:4px 0;}
.ai-chips{padding:8px 12px;display:flex;flex-wrap:wrap;gap:6px;flex-shrink:0;border-top:1px solid var(--border);}
.chip{background:var(--surf3);border:1px solid var(--border);border-radius:99px;padding:4px 12px;font-size:11px;color:var(--muted);cursor:pointer;transition:border-color .2s,color .2s,background .2s;}
.chip:hover{border-color:var(--cyan);color:var(--cyan);background:var(--cyan-dim);}
.ai-input-row{padding:10px 12px;border-top:1px solid var(--border);display:flex;gap:8px;flex-shrink:0;}
.ai-input{flex:1;background:var(--surf2);border:1px solid var(--border);border-radius:6px;padding:8px 10px;color:var(--text);font-size:13px;resize:none;height:36px;transition:border-color .15s;}
.ai-input:focus{outline:none;border-color:var(--cyan);}
.ai-send{background:var(--cyan);color:#000;border-radius:6px;width:36px;height:36px;font-size:16px;display:flex;align-items:center;justify-content:center;font-weight:700;transition:opacity .2s,transform .1s;flex-shrink:0;}
.ai-send:hover{opacity:.85;}
.ai-send:active{transform:scale(.95);}

/* Toast */
#toast{position:fixed;bottom:24px;right:24px;z-index:9999;display:flex;flex-direction:column;gap:8px;}
.toast-item{background:var(--surf2);border:1px solid var(--border);border-radius:8px;padding:12px 16px;font-size:13px;min-width:220px;animation:slide-in .25s ease;box-shadow:0 8px 24px rgba(0,0,0,.4);}
.toast-item.success{border-color:rgba(34,197,94,.4);color:var(--green);}
.toast-item.error{border-color:rgba(239,68,68,.4);color:var(--red);}
@keyframes slide-in{from{transform:translateX(120%);opacity:0;}to{transform:translateX(0);opacity:1;}}
@keyframes slide-out{from{transform:translateX(0);opacity:1;}to{transform:translateX(120%);opacity:0;}}
</style>
</head>
<body>

<!-- ══════════════════════════════════════════════ LANDING ══ -->
<div id="landing">

<nav class="nav">
  <div class="nav-logo">CalcPad AI</div>
  <div class="nav-right">
    <a class="nav-link" href="#features">Features</a>
    <a class="nav-link" href="#templates">Templates</a>
    <a class="nav-link" href="#pricing">Pricing</a>
    <button class="nav-launch" onclick="openApp()">Open Calculator →</button>
  </div>
</nav>

<section class="hero">
  <div class="hero-badge">⚡ AI-Powered Engineering Calculations</div>
  <h1>Engineering Calc Sheets<br>for the <span class="c">AI</span> <span class="a">Age</span></h1>
  <p class="hero-sub">8 validated mechanical engineering templates. Real formula engines. Unit-aware math. AI-powered template selection. PDF export. 100% free.</p>
  <div class="hero-actions">
    <button class="hero-cta" onclick="openApp()">
      <span>Start Calculating</span>
      <span>→</span>
    </button>
    <span class="hero-secondary">No login required</span>
  </div>
</section>

<div class="stats">
  <div class="stat"><div class="stat-num" data-target="8">0</div><div class="stat-label">Templates</div></div>
  <div class="stat"><div class="stat-num" data-target="6">0</div><div class="stat-label">Standards (ASME, AISC…)</div></div>
  <div class="stat"><div class="stat-num" data-target="100">0</div><div class="stat-label">% Free — Open Source</div></div>
  <div class="stat"><div class="stat-num" data-target="0">0</div><div class="stat-label" style="color:var(--amber)">Installation Required</div></div>
</div>

<div class="features" id="features">
  <div class="section-head">
    <h2>Everything Mechanical Engineers Need</h2>
    <p>No desktop install. No license dongles. Real engineering math in your browser.</p>
  </div>
  <div class="feat-grid">
    <div class="feat-card">
      <div class="feat-icon">🧮</div>
      <h3>Unit-Aware Engine</h3>
      <p>Formulas evaluate in SI units with automatic scaling — Pa → MPa, m → mm, N·m displayed correctly every time.</p>
    </div>
    <div class="feat-card">
      <div class="feat-icon">🤖</div>
      <h3>AI Template Selection</h3>
      <p>Describe your problem in plain English. CalcPad AI identifies the right calculation template and loads it instantly.</p>
    </div>
    <div class="feat-card">
      <div class="feat-icon">✅</div>
      <h3>Automatic Safety Checks</h3>
      <p>Every template includes PASS/FAIL checks against ASME, AISC, VDI 2230, and Shigley safety factor requirements.</p>
    </div>
    <div class="feat-card">
      <div class="feat-icon">📄</div>
      <h3>Professional PDF Export</h3>
      <p>One click produces a stamped calculation sheet — given parameters, results table, and colour-coded safety checks.</p>
    </div>
    <div class="feat-card">
      <div class="feat-icon">🔁</div>
      <h3>Live Recalculation</h3>
      <p>Change any input variable and recalculate immediately. Every formula updates sequentially — no stale results.</p>
    </div>
    <div class="feat-card">
      <div class="feat-icon">⚙️</div>
      <h3>Validated Formulas</h3>
      <p>Darcy-Weisbach, Wahl correction, Modified Goodman, Von Mises — industry-standard equations, not approximations.</p>
    </div>
  </div>
</div>

<div class="templates-preview" id="templates">
  <div class="section-head">
    <h2>8 Engineering Templates</h2>
    <p>More templates added regularly. Request via GitHub issues.</p>
  </div>
  <div class="tpl-chips" id="landing-chips"></div>
</div>

<div class="pricing" id="pricing">
  <div class="section-head">
    <h2>Pricing</h2>
    <p>Self-hosted and free. No accounts, no telemetry, no limits.</p>
  </div>
  <div class="price-grid">
    <div class="price-card">
      <div class="price-tier">Self-Hosted</div>
      <div class="price-amount"><sup>$</sup>0</div>
      <div class="price-period">forever / run locally</div>
      <button class="price-btn outline" onclick="openApp()">Open App</button>
      <ul class="price-feat">
        <li>All 8 templates</li>
        <li>PDF export</li>
        <li>No account needed</li>
        <li>No internet required</li>
      </ul>
    </div>
    <div class="price-card featured">
      <div class="price-tier" style="color:var(--cyan)">Cloud (Coming Soon)</div>
      <div class="price-amount" style="color:var(--cyan)"><sup>$</sup>29</div>
      <div class="price-period">/ month / engineer</div>
      <button class="price-btn fill" disabled style="opacity:.5;cursor:not-allowed;">Notify Me</button>
      <ul class="price-feat">
        <li>Cloud save &amp; share</li>
        <li>Team collaboration</li>
        <li>Custom templates</li>
        <li>Priority support</li>
      </ul>
    </div>
    <div class="price-card">
      <div class="price-tier">Enterprise</div>
      <div class="price-amount"><sup>$</sup>79</div>
      <div class="price-period">/ month / engineer</div>
      <button class="price-btn outline" disabled style="opacity:.5;cursor:not-allowed;">Contact Sales</button>
      <ul class="price-feat">
        <li>SSO + audit logs</li>
        <li>On-prem deployment</li>
        <li>API access</li>
        <li>SLA + support</li>
      </ul>
    </div>
  </div>
</div>

<div class="lnd-footer">
  CalcPad AI — built with FastAPI + Python | <a href="#" onclick="openApp();return false;">Open Calculator →</a>
</div>

</div>
<!-- /landing -->

<!-- ══════════════════════════════════════════════ APP ══ -->
<div id="app">

<header class="app-header">
  <div class="app-logo">Calc<span>Pad</span> <span style="color:var(--text);font-size:12px;font-weight:400;">AI</span></div>
  <div class="hdr-sep"></div>
  <input class="app-title-input" id="calc-title" type="text" placeholder="Untitled Calculation…" value="Engineering Calculation">
  <div style="flex:1"></div>
  <button class="hdr-btn run" onclick="runCalc()">▶ Run</button>
  <button class="hdr-btn pdf" onclick="exportPDF()">⬇ PDF</button>
  <div class="hdr-sep"></div>
  <button class="hdr-btn ghost" onclick="closeApp()">← Back</button>
</header>

<div class="app-body">

  <!-- Sidebar -->
  <aside class="sidebar">
    <div class="sb-head">Templates</div>
    <div id="sb-list">
      <div style="padding:20px;color:var(--muted);font-size:12px;">Loading…</div>
    </div>
  </aside>

  <!-- Editor -->
  <main class="editor" id="editor">
    <div class="empty-state">
      <span class="es-icon">📐</span>
      <h3>Select a Template</h3>
      <p>Choose a calculation template from the sidebar, or describe your problem to the AI assistant on the right.</p>
      <div class="es-arrow">← Pick a template  ·  or  ·  Ask AI →</div>
    </div>
  </main>

  <!-- AI Panel -->
  <aside class="ai-panel">
    <div class="ai-head">
      <div class="ai-dot"></div>
      <div class="ai-title">AI Assistant <span>beta</span></div>
    </div>
    <div class="ai-msgs" id="ai-msgs">
      <div class="msg ai">Hi! Describe your engineering problem and I'll load the right calculation template for you.</div>
      <div class="msg system">Try the quick prompts below ↓</div>
    </div>
    <div class="ai-chips">
      <div class="chip" onclick="aiPrompt('shaft torque fatigue analysis')">Shaft fatigue</div>
      <div class="chip" onclick="aiPrompt('beam deflection steel span')">Beam deflection</div>
      <div class="chip" onclick="aiPrompt('bolt preload tightening torque')">Bolt preload</div>
      <div class="chip" onclick="aiPrompt('pressure vessel hoop stress')">Pressure vessel</div>
      <div class="chip" onclick="aiPrompt('helical spring wahl correction')">Spring design</div>
      <div class="chip" onclick="aiPrompt('pipe flow pressure drop water')">Pipe flow</div>
      <div class="chip" onclick="aiPrompt('heat conduction convection wall')">Heat transfer</div>
      <div class="chip" onclick="aiPrompt('fillet weld strength aisc')">Weld joint</div>
    </div>
    <div class="ai-input-row">
      <textarea class="ai-input" id="ai-input" placeholder="Describe your calculation…" onkeydown="aiKey(event)"></textarea>
      <button class="ai-send" onclick="aiSend()">↑</button>
    </div>
  </aside>

</div>
</div>
<!-- /app -->

<div id="toast"></div>

<script>
'use strict';

// ── State ──────────────────────────────────────────────────────────────────────
let currentTemplate = null;
let lastResults = null;
let templates = [];

// ── Boot ──────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  animateCounters();
  await loadTemplates();
});

async function loadTemplates() {
  try {
    const r = await fetch('/api/templates');
    templates = await r.json();
    renderSidebar(templates);
    renderLandingChips(templates);
  } catch(e) {
    console.error('Failed to load templates', e);
  }
}

function renderSidebar(tpls) {
  const el = document.getElementById('sb-list');
  el.innerHTML = tpls.map(t => `
    <div class="sb-item" id="sb-${t.id}" onclick="selectTemplate('${t.id}')">
      <span class="sb-item-icon">${t.icon}</span>
      <div><div class="sb-item-name">${t.name}</div><div class="sb-item-cat">${t.category}</div></div>
    </div>`).join('');
}

function renderLandingChips(tpls) {
  const el = document.getElementById('landing-chips');
  if(!el) return;
  el.innerHTML = tpls.map(t => `<div class="tpl-chip">${t.icon} ${t.name}</div>`).join('');
}

// ── View switching ─────────────────────────────────────────────────────────────
function openApp() {
  document.getElementById('app').classList.add('visible');
  document.body.style.overflow = 'hidden';
}
function closeApp() {
  document.getElementById('app').classList.remove('visible');
  document.body.style.overflow = '';
}

// ── Template loading ──────────────────────────────────────────────────────────
async function selectTemplate(id) {
  // Update sidebar highlight
  document.querySelectorAll('.sb-item').forEach(el => el.classList.remove('active'));
  const sbEl = document.getElementById('sb-' + id);
  if(sbEl) sbEl.classList.add('active');

  try {
    const r = await fetch('/api/templates/' + id);
    currentTemplate = await r.json();
    renderEditor(currentTemplate);
    await runCalc();
  } catch(e) {
    toast('Failed to load template: ' + e.message, 'error');
  }
}

function renderEditor(tpl) {
  const editor = document.getElementById('editor');
  const vars = tpl.variables;
  const varRows = Object.entries(vars).map(([sym, v]) => `
    <tr>
      <td><span class="var-sym">${sym}</span></td>
      <td>${v.label}</td>
      <td><input class="var-input" data-sym="${sym}" value="${v.value}" type="number" step="any" onchange="onVarChange()"></td>
      <td><span class="var-unit">${v.unit}</span></td>
      <td style="color:var(--muted);font-size:12px;">${v.description}</td>
    </tr>`).join('');

  editor.innerHTML = `
    <div class="block">
      <div class="block-head">
        <div class="block-title">${tpl.icon} ${tpl.name} <span class="block-tag">${tpl.category}</span></div>
        <div style="font-size:12px;color:var(--muted);">${tpl.description}</div>
      </div>
      <table class="calc-table">
        <thead><tr><th>Symbol</th><th>Parameter</th><th>Value</th><th>Unit</th><th>Notes</th></tr></thead>
        <tbody id="var-tbody">${varRows}</tbody>
      </table>
    </div>
    <div class="block" id="results-block" style="display:none;">
      <div class="block-head"><div class="block-title">📊 Calculated Results</div></div>
      <table class="calc-table">
        <thead><tr><th>Parameter</th><th>Symbol</th><th>Result</th><th>Unit</th></tr></thead>
        <tbody id="results-tbody"></tbody>
      </table>
    </div>
    <div class="block" id="checks-block" style="display:none;">
      <div class="block-head"><div class="block-title">✅ Safety Checks</div></div>
      <table class="calc-table">
        <thead><tr><th>Check</th><th>Value vs Limit</th><th>Standard</th><th>Status</th></tr></thead>
        <tbody id="checks-tbody"></tbody>
      </table>
    </div>`;
}

function onVarChange() {
  // Debounced auto-run
  clearTimeout(onVarChange._t);
  onVarChange._t = setTimeout(runCalc, 600);
}

// ── Run calculation ───────────────────────────────────────────────────────────
async function runCalc() {
  if(!currentTemplate) return;

  // Collect current variable values from inputs
  const userVars = {};
  document.querySelectorAll('.var-input').forEach(inp => {
    const sym = inp.dataset.sym;
    const val = parseFloat(inp.value);
    if(!isNaN(val)) userVars[sym] = {value: val};
  });

  try {
    const r = await fetch('/api/run', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({template_id: currentTemplate.id, variables: userVars})
    });
    const data = await r.json();
    if(!r.ok) throw new Error(data.detail || 'Calculation failed');
    lastResults = data;
    renderResults(data);
  } catch(e) {
    toast('Calculation error: ' + e.message, 'error');
  }
}

function renderResults(data) {
  // Results table
  const rBlock = document.getElementById('results-block');
  const rBody  = document.getElementById('results-tbody');
  if(rBlock && rBody) {
    rBody.innerHTML = data.results.map(r => `
      <tr>
        <td>${r.label}</td>
        <td><span class="var-sym">${r.id}</span></td>
        <td><span class="result-val ${r.value === null ? 'error' : ''}">${r.display}</span></td>
        <td><span class="var-unit">${r.unit}</span></td>
      </tr>`).join('');
    rBlock.style.display = '';
  }

  // Checks table
  const cBlock = document.getElementById('checks-block');
  const cBody  = document.getElementById('checks-tbody');
  if(cBlock && cBody) {
    cBody.innerHTML = data.checks.map(ch => `
      <tr>
        <td>${ch.label}</td>
        <td style="font-family:'IBM Plex Mono',monospace;font-size:12px;">${ch.display}</td>
        <td style="font-size:12px;color:var(--muted);">${ch.standard}</td>
        <td><span class="check-badge ${ch.passed ? 'pass' : 'fail'}">${ch.passed ? '✓ PASS' : '✗ FAIL'}</span></td>
      </tr>`).join('');
    cBlock.style.display = '';

    // Update header with overall status
    const head = cBlock.querySelector('.block-title');
    if(head) head.innerHTML = data.all_passed
      ? '✅ Safety Checks — <span style="color:var(--green)">ALL PASS</span>'
      : '⚠️ Safety Checks — <span style="color:var(--red)">REVIEW REQUIRED</span>';
  }
}

// ── PDF Export ────────────────────────────────────────────────────────────────
async function exportPDF() {
  if(!currentTemplate || !lastResults) {
    toast('Run a calculation first.', 'error'); return;
  }
  toast('Generating PDF…');
  const userVars = {};
  document.querySelectorAll('.var-input').forEach(inp => {
    const sym = inp.dataset.sym;
    const tplVar = currentTemplate.variables[sym] || {};
    userVars[sym] = {
      value: parseFloat(inp.value),
      unit: tplVar.unit || '',
      label: tplVar.label || sym,
      description: tplVar.description || ''
    };
  });
  const payload = {
    title: document.getElementById('calc-title').value || 'Engineering Calculation',
    description: currentTemplate.description || '',
    author: 'CalcPad AI',
    project: '',
    date: new Date().toISOString().slice(0,10),
    variables: userVars,
    results: lastResults.results,
    checks: lastResults.checks,
  };
  try {
    const r = await fetch('/api/export/pdf', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload)
    });
    if(!r.ok) {
      const d = await r.json();
      throw new Error(d.detail || 'PDF failed');
    }
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = 'calcpad_export.pdf'; a.click();
    URL.revokeObjectURL(url);
    toast('PDF downloaded!', 'success');
  } catch(e) {
    toast('PDF error: ' + e.message, 'error');
  }
}

// ── AI Assistant ──────────────────────────────────────────────────────────────
function aiPrompt(text) {
  document.getElementById('ai-input').value = text;
  aiSend();
}

function aiKey(e) {
  if(e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); aiSend(); }
}

async function aiSend() {
  const inp = document.getElementById('ai-input');
  const text = inp.value.trim();
  if(!text) return;
  inp.value = '';

  addAIMsg(text, 'user');
  addAIMsg('Thinking…', 'ai', 'ai-thinking');

  try {
    const r = await fetch('/api/generate', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({description: text})
    });
    const data = await r.json();
    removeAIMsg('ai-thinking');
    addAIMsg(data.message, 'ai');
    await selectTemplate(data.template_id);
  } catch(e) {
    removeAIMsg('ai-thinking');
    addAIMsg('Error: ' + e.message, 'ai');
  }
}

function addAIMsg(text, role, id) {
  const el = document.createElement('div');
  el.className = 'msg ' + role;
  if(id) el.id = id;
  el.textContent = text;
  const msgs = document.getElementById('ai-msgs');
  msgs.appendChild(el);
  msgs.scrollTop = msgs.scrollHeight;
}

function removeAIMsg(id) {
  const el = document.getElementById(id);
  if(el) el.remove();
}

// ── Counter animation ─────────────────────────────────────────────────────────
function animateCounters() {
  document.querySelectorAll('[data-target]').forEach(el => {
    const target = parseInt(el.dataset.target);
    const dur = 1200;
    const step = 16;
    const inc = target / (dur / step);
    let cur = 0;
    const t = setInterval(() => {
      cur = Math.min(cur + inc, target);
      el.textContent = Math.round(cur);
      if(cur >= target) clearInterval(t);
    }, step);
  });
}

// ── Toast notifications ───────────────────────────────────────────────────────
function toast(msg, type) {
  const cont = document.getElementById('toast');
  const el = document.createElement('div');
  el.className = 'toast-item' + (type ? ' ' + type : '');
  el.textContent = msg;
  cont.appendChild(el);
  setTimeout(() => {
    el.style.animation = 'slide-out .25s ease forwards';
    setTimeout(() => el.remove(), 260);
  }, 3200);
}
</script>
</body>
</html>"""


# ═══════════════════════════════════════════════════════════════════════════════
#  FASTAPI APPLICATION
# ═══════════════════════════════════════════════════════════════════════════════

app = FastAPI(title="CalcPad AI", version="1.0.0", docs_url="/docs")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Pydantic models ────────────────────────────────────────────────────────────

class RunRequest(BaseModel):
    template_id: str
    variables: Optional[Dict[str, Any]] = {}


class EvalRequest(BaseModel):
    variables: Dict[str, Any]
    expression: str


class GenerateRequest(BaseModel):
    description: str


class PDFRequest(BaseModel):
    title: str = "Engineering Calculation"
    description: str = ""
    author: str = ""
    project: str = ""
    date: str = ""
    variables: Optional[Dict[str, Any]] = {}
    results: Optional[List[Dict[str, Any]]] = []
    checks: Optional[List[Dict[str, Any]]] = []


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def root() -> HTMLResponse:
    return HTMLResponse(content=HTML_CONTENT)


@app.get("/api/templates", summary="List all templates")
async def list_templates() -> List[Dict[str, Any]]:
    return [
        {
            "id":          tid,
            "name":        t["name"],
            "category":    t["category"],
            "icon":        t["icon"],
            "description": t["description"],
        }
        for tid, t in TEMPLATES.items()
    ]


@app.get("/api/templates/{template_id}", summary="Get full template definition")
async def get_template(template_id: str) -> Dict[str, Any]:
    if template_id not in TEMPLATES:
        raise HTTPException(status_code=404, detail=f"Template '{template_id}' not found")
    return {"id": template_id, **TEMPLATES[template_id]}


@app.post("/api/run", summary="Run a template calculation")
async def run_template(req: RunRequest) -> Dict[str, Any]:
    try:
        return CALC.run_template(req.template_id, req.variables or {})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/evaluate", summary="Evaluate a single expression")
async def evaluate_expr(req: EvalRequest) -> Dict[str, Any]:
    try:
        value = CALC.evaluate(req.variables, req.expression)
        return {"value": value, "display": f"{value:.4g}"}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/generate", summary="AI template suggestion from natural language")
async def ai_generate(req: GenerateRequest) -> Dict[str, Any]:
    return AI.generate(req.description)


@app.post("/api/export/pdf", summary="Export calculation as PDF")
async def export_pdf(req: PDFRequest) -> Response:
    try:
        pdf_bytes = generate_pdf(req.model_dump())
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="calcpad_export.pdf"'},
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {exc}") from exc


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    print()
    print("  ╔══════════════════════════════════════╗")
    print("  ║       CalcPad AI  v1.0               ║")
    print("  ║  Engineering Calculation Platform    ║")
    print("  ╚══════════════════════════════════════╝")
    print()
    print("  → Open  http://localhost:8000")
    print("  → Docs  http://localhost:8000/docs")
    print()

    uvicorn.run(app, host="0.0.0.0", port=8000, reload=False)
