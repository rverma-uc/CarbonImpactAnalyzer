
import adsk.core
import adsk.fusion
import traceback
import os
import tempfile
import pathlib
import platform

# ---------------------------------------------------------------------------
# Embodied Carbon Emission Factors (kg CO2e per kg of material)
# Source: ICE Database v3.0 / ECOINVENT averages
# ---------------------------------------------------------------------------
CARBON_FACTORS = {
    # Steels
    "steel":                5.04,
    "stainless steel":      6.15,
    "sheet metal":          1.46,
    # Aluminums
    "aluminum":             8.24,
    "aluminium":            8.24,
    "aluminum alloy":       8.24,
    # Copper / Brass
    "copper":               3.83,
    "brass":                3.50,
    # Plastics
    "abs plastic":          3.50,
    "nylon":                7.90,
    "polyethylene":         2.00,
    "polypropylene":        1.95,
    "polycarbonate":        7.60,
    "pla":                  3.80,
    "petg":                 3.40,
    "tpu":                  4.20,
    "generic plastic":      3.50,
    # Composites
    "carbon fiber":        24.00,
    "fiberglass":           7.60,
    # Titanium
    "titanium":            35.00,
    # Rubber
    "rubber":               3.20,
    # Wood
    "wood":                 0.46,
    "plywood":              0.81,
    # Ceramics / Glass
    "glass":                1.35,
    "ceramic":              1.20,
    # Default fallback
    "__default__":          2.50,
}

# Add-in globals
_handlers  = []
_app       = None
_ui        = None

ADDIN_NAME   = "CarbonImpact"
COMMAND_ID   = "CarbonImpactCmd"
BUTTON_LABEL = "Carbon Impact"
TOOLTIP      = "Estimate the embodied CO\u2082e (carbon impact) of all solid bodies in the active design."
PANEL_ID     = "UtilityPanel"


# ---------------------------------------------------------------------------
# Helper: emission factor lookup
# ---------------------------------------------------------------------------
def get_carbon_factor(material_name: str) -> tuple:
    """Return (factor, matched_key) for a given material name string."""
    name_lower = material_name.lower().strip()
    if name_lower in CARBON_FACTORS:
        return CARBON_FACTORS[name_lower], name_lower
    best_key, best_len = None, 0
    for key in CARBON_FACTORS:
        if key == "__default__":
            continue
        if key in name_lower and len(key) > best_len:
            best_key, best_len = key, len(key)
    if best_key:
        return CARBON_FACTORS[best_key], best_key
    return CARBON_FACTORS["__default__"], "__default__"


# ---------------------------------------------------------------------------
# Helper: collect body data
# ---------------------------------------------------------------------------
def collect_body_data(design: adsk.fusion.Design) -> list:
    rows = []
    root = design.rootComponent

    def process_component(comp, prefix):
        for body in comp.bRepBodies:
            if not body.isSolid:
                continue
            mat_name = "Generic Material"
            try:
                if body.material:
                    mat_name = body.material.name
            except Exception:
                pass
            volume_cm3 = 0.0
            mass_kg    = 0.0
            try:
                props      = body.physicalProperties
                volume_cm3 = props.volume
                mass_kg    = props.mass
            except Exception:
                pass
            factor, matched = get_carbon_factor(mat_name)
            rows.append({
                "name":         prefix + body.name,
                "component":    comp.name,
                "material":     mat_name,
                "volume_cm3":   volume_cm3,
                "mass_kg":      mass_kg,
                "carbon_factor":factor,
                "carbon_kg":    mass_kg * factor,
                "matched_key":  matched,
            })

    process_component(root, "")

    def walk(occurrences, depth=0):
        for occ in occurrences:
            process_component(occ.component, "  " * depth + occ.name + " / ")
            if occ.childOccurrences:
                walk(occ.childOccurrences, depth + 1)

    walk(root.occurrences)
    return rows


# ---------------------------------------------------------------------------
# Helper: build HTML report
# ---------------------------------------------------------------------------
def build_html_report(rows: list, design_name: str) -> str:
    total_mass   = sum(r["mass_kg"]   for r in rows)
    total_carbon = sum(r["carbon_kg"] for r in rows)
    rows_sorted  = sorted(rows, key=lambda r: r["carbon_kg"], reverse=True)
    max_carbon   = rows_sorted[0]["carbon_kg"] if rows_sorted else 1.0

    table_rows = ""
    for r in rows_sorted:
        pct = (r["carbon_kg"] / max_carbon * 100) if max_carbon > 0 else 0
        bar = f'<div style="background:#e74c3c;height:10px;width:{pct:.1f}%;border-radius:3px;"></div>'
        badge = (' <span style="font-size:10px;color:#e67e22;" title="No exact match \u2013 using default factor">[est.]</span>'
                 if r["matched_key"] == "__default__" else "")
        table_rows += (
            f"<tr>"
            f"<td style=\"padding:5px 8px;border-bottom:1px solid #2a2a2a;\">{r['name']}</td>"
            f"<td style=\"padding:5px 8px;border-bottom:1px solid #2a2a2a;\">{r['material']}{badge}</td>"
            f"<td style=\"padding:5px 8px;border-bottom:1px solid #2a2a2a;text-align:right;\">{r['mass_kg']:.4f}</td>"
            f"<td style=\"padding:5px 8px;border-bottom:1px solid #2a2a2a;text-align:right;\">{r['carbon_factor']:.2f}</td>"
            f"<td style=\"padding:5px 8px;border-bottom:1px solid #2a2a2a;\">"
            f"{bar}<span style=\"font-size:11px;\">{r['carbon_kg']:.4f} kg CO\u2082e</span></td>"
            f"</tr>"
        )

    km_equiv = total_carbon / 0.21
    return f"""<!DOCTYPE html>
<html><head><meta charset=\"UTF-8\"><title>Carbon Impact</title>
<style>
body{{font-family:'Segoe UI',Arial,sans-serif;background:#1a1a1a;color:#e0e0e0;margin:0;padding:16px;}}
h2{{color:#4CAF50;margin-bottom:4px;}}
.subtitle{{color:#888;font-size:13px;margin-bottom:16px;}}
.summary-box{{display:flex;gap:20px;margin-bottom:20px;flex-wrap:wrap;}}
.kpi{{background:#2a2a2a;border-radius:8px;padding:12px 20px;min-width:150px;flex:1;}}
.kpi-label{{font-size:12px;color:#aaa;margin-bottom:4px;}}
.kpi-value{{font-size:22px;font-weight:bold;color:#4CAF50;}}
.kpi-unit{{font-size:12px;color:#aaa;}}
table{{width:100%;border-collapse:collapse;font-size:13px;background:#222;}}
thead tr{{background:#2d2d2d;}}
th{{padding:8px;text-align:left;color:#aaa;border-bottom:2px solid #444;font-weight:600;}}
tbody tr:hover{{background:#2d2d2d;}}
.note{{margin-top:16px;font-size:11px;color:#666;border-top:1px solid #333;padding-top:10px;}}
</style></head><body>
<h2>\U0001f331 Carbon Impact Report</h2>
<div class=\"subtitle\">Design: <strong>{design_name}</strong> &nbsp;|&nbsp; {len(rows)} solid body(ies) analysed</div>
<div class=\"summary-box\">
  <div class=\"kpi\"><div class=\"kpi-label\">Total Mass</div><div class=\"kpi-value\">{total_mass:.3f}</div><div class=\"kpi-unit\">kg</div></div>
  <div class=\"kpi\"><div class=\"kpi-label\">Total Embodied Carbon</div><div class=\"kpi-value\">{total_carbon:.3f}</div><div class=\"kpi-unit\">kg CO\u2082e</div></div>
  <div class=\"kpi\"><div class=\"kpi-label\">Car Equivalent</div><div class=\"kpi-value\">{km_equiv:.1f}</div><div class=\"kpi-unit\">km driven (petrol car)</div></div>
</div>
<table><thead><tr>
  <th>Body</th><th>Material</th>
  <th style=\"text-align:right;\">Mass (kg)</th>
  <th style=\"text-align:right;\">Factor (kg CO\u2082e/kg)</th>
  <th>Carbon Impact</th>
</tr></thead><tbody>{table_rows}</tbody></table>
<div class=\"note\">\u26a0\ufe0f Emission factors: ICE Database v3.0 / Ecoinvent averages.
[est.] = default factor (2.50 kg CO\u2082e/kg) used \u2014 no specific factor found for that material name.
Assign standard Fusion Physical Material names (e.g. \"Aluminum\", \"Steel\", \"ABS Plastic\") for best accuracy.
Embodied carbon (manufacturing phase) only \u2014 excludes use-phase and end-of-life emissions.</div>
</body></html>"""


# ---------------------------------------------------------------------------
# Command Execute Handler
# ---------------------------------------------------------------------------
class CarbonImpactExecuteHandler(adsk.core.CommandEventHandler):
    def __init__(self):
        super().__init__()

    def notify(self, args: adsk.core.CommandEventArgs):
        try:
            app    = adsk.core.Application.get()
            ui     = app.userInterface
            design = adsk.fusion.Design.cast(app.activeProduct)

            if not design:
                ui.messageBox(
                    "No active Fusion design found.\nPlease open a design first.",
                    "Carbon Impact",
                    adsk.core.MessageBoxButtonTypes.OKButtonType,
                    adsk.core.MessageBoxIconTypes.WarningIconType)
                return

            rows = collect_body_data(design)

            if not rows:
                ui.messageBox(
                    "No solid bodies found in the active design.\n"
                    "Ensure the design contains solid bodies with Physical Materials assigned.",
                    "Carbon Impact",
                    adsk.core.MessageBoxButtonTypes.OKButtonType,
                    adsk.core.MessageBoxIconTypes.InformationIconType)
                return

            total_mass   = sum(r["mass_kg"]   for r in rows)
            total_carbon = sum(r["carbon_kg"] for r in rows)

            # Try HTML palette first
            try:
                palette_id = f"{COMMAND_ID}_Palette"
                existing   = ui.palettes.itemById(palette_id)
                if existing:
                    existing.deleteMe()

                html     = build_html_report(rows, design.rootComponent.name)
                tmp_html = pathlib.Path(tempfile.gettempdir()) / "fusion_carbon_report.html"
                tmp_html.write_text(html, encoding="utf-8")

                palette = ui.palettes.add(
                    palette_id,
                    "\U0001f331 Carbon Impact Report",
                    tmp_html.as_uri(),
                    True, True, True, 920, 620
                )
                palette.dockingState = adsk.core.PaletteDockingStates.PaletteDockStateFloating

            except Exception:
                # Fallback: plain-text message box
                lines = [
                    f"{'Body':<38} {'Material':<22} {'Mass(kg)':>10} {'CO2e(kg)':>12}",
                    "-" * 86
                ]
                for r in sorted(rows, key=lambda x: x["carbon_kg"], reverse=True):
                    est = " [est.]" if r["matched_key"] == "__default__" else ""
                    lines.append(
                        f"{r['name'][:37]:<38} {(r['material'][:14]+est):<22} "
                        f"{r['mass_kg']:>10.4f} {r['carbon_kg']:>12.4f}"
                    )
                lines += [
                    "-" * 86,
                    f"{'TOTAL':<38} {'':<22} {total_mass:>10.4f} {total_carbon:>12.4f}",
                    "",
                    f"\u2248 {total_carbon/0.21:.1f} km by petrol car",
                    "[est.] = default factor used (2.50 kg CO2e/kg)"
                ]
                ui.messageBox(
                    "\n".join(lines), "Carbon Impact Report",
                    adsk.core.MessageBoxButtonTypes.OKButtonType,
                    adsk.core.MessageBoxIconTypes.InformationIconType)

        except Exception:
            adsk.core.Application.get().userInterface.messageBox(
                f"Carbon Impact error:\n{traceback.format_exc()}", "Error",
                adsk.core.MessageBoxButtonTypes.OKButtonType,
                adsk.core.MessageBoxIconTypes.CriticalIconType)


# ---------------------------------------------------------------------------
# Command Created Handler
# ---------------------------------------------------------------------------
class CarbonImpactCreatedHandler(adsk.core.CommandCreatedEventHandler):
    def __init__(self):
        super().__init__()

    def notify(self, args: adsk.core.CommandCreatedEventArgs):
        try:
            cmd = args.command
            cmd.isExecutedWhenPreEmpted = False
            handler = CarbonImpactExecuteHandler()
            cmd.execute.add(handler)
            _handlers.append(handler)
        except Exception:
            if _ui:
                _ui.messageBox(f"CommandCreated error:\n{traceback.format_exc()}")


# ---------------------------------------------------------------------------
# Add-In entry points
# ---------------------------------------------------------------------------
def run(context):
    global _app, _ui
    try:
        _app = adsk.core.Application.get()
        _ui  = _app.userInterface

        cmd_defs = _ui.commandDefinitions
        old = cmd_defs.itemById(COMMAND_ID)
        if old:
            old.deleteMe()

        cmd_def = cmd_defs.addButtonDefinition(
            COMMAND_ID, BUTTON_LABEL, TOOLTIP
        )

        # Add button to UTILITIES panel
        try:
            panel = _ui.allToolbarPanels.itemById(PANEL_ID)
            if panel:
                ctrl = panel.controls.itemById(COMMAND_ID)
                if ctrl:
                    ctrl.deleteMe()
                panel.controls.addCommand(cmd_def)
        except Exception:
            pass

        handler = CarbonImpactCreatedHandler()
        cmd_def.commandCreated.add(handler)
        _handlers.append(handler)

    except Exception:
        if _ui:
            _ui.messageBox(f"Carbon Impact start error:\n{traceback.format_exc()}")


def stop(context):
    global _handlers
    try:
        ui = adsk.core.Application.get().userInterface
        try:
            panel = ui.allToolbarPanels.itemById(PANEL_ID)
            if panel:
                ctrl = panel.controls.itemById(COMMAND_ID)
                if ctrl:
                    ctrl.deleteMe()
        except Exception:
            pass
        cmd = ui.commandDefinitions.itemById(COMMAND_ID)
        if cmd:
            cmd.deleteMe()
        try:
            palette = ui.palettes.itemById(f"{COMMAND_ID}_Palette")
            if palette:
                palette.deleteMe()
        except Exception:
            pass
        _handlers.clear()
    except Exception:
        pass
