"""
Fusion script: creates the user parameters from parameters.csv in the active design.
Run: Utilities -> Add-Ins -> Scripts -> "+" -> pick this folder -> Run.

NOT TESTED: written without Fusion at hand. It only adds user parameters, it draws nothing.
If it fails, type the parameters in by hand (Modify -> Change Parameters); the CSV is the source.
"""
import csv
import os
import traceback

import adsk.core
import adsk.fusion


def run(context):
    ui = None
    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        design = adsk.fusion.Design.cast(app.activeProduct)
        params = design.userParameters
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "parameters.csv")
        added = 0
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if params.itemByName(row["name"]) is None:
                    params.add(row["name"], adsk.core.ValueInput.createByString(row["expression"]),
                               row["unit"], row["comment"])
                    added += 1
        ui.messageBox(f"{added} parameters added")
    except Exception:
        if ui:
            ui.messageBox("Failed:\n" + traceback.format_exc())
