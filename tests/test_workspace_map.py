import json
from pathlib import Path
import shutil
import subprocess
import unittest


MODEL = Path(__file__).resolve().parents[1] / "config/omarchy/plugins/kiat.workspace-map/Model.js"


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise the QML JavaScript model")
class WorkspaceMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        script = r"""
const fs = require("fs");
const vm = require("vm");
const model = {};
vm.createContext(model);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8").replace(/^\.pragma library\s*/, ""), model);
const bindings = [
    {description: "Toggle scratchpad", modmask: 72, key: "S"},
    {description: "Toggle Quake console", modmask: 64, key: "grave"},
    {description: "Unrelated", modmask: 64, key: "X"}
];
const shortcuts = model.specialWorkspaceShortcuts(bindings);
const monitorA = {name: "A", description: "First", activeWorkspace: {id: 1}};
const monitorB = {name: "B", description: "Second", activeWorkspace: {id: 21}};
const workspaces = [
    {id: 1, name: "1", monitor: monitorA},
    {id: -1337, name: "Named workspace", monitor: monitorA},
    {id: -98, name: "special:scratchpad", monitor: monitorA},
    {id: -97, name: "special:qconsole", monitor: monitorB},
    {id: -96, name: "special:custom", monitor: monitorB},
    {id: 21, name: "21", monitor: monitorB}
];
const hyprland = {
    monitors: {values: [monitorA, monitorB]},
    workspaces: {values: workspaces},
    toplevels: {values: []}
};
const grouped = model.buildWorkspaceData(hyprland, {}, shortcuts);
hyprland.workspaces.values = workspaces.filter(ws => !ws.name.startsWith("special:"));
const ordinary = model.buildWorkspaceData(hyprland, {}, shortcuts);
console.log(JSON.stringify({grouped, ordinary, shortcuts}));
"""
        result = subprocess.run(
            ["node", "-e", script, str(MODEL)], check=True, capture_output=True, text=True
        )
        cls.data = json.loads(result.stdout)

    def test_special_workspaces_have_their_own_column(self):
        first, second, special = self.data["grouped"]
        self.assertEqual([ws["name"] for ws in first["workspaces"]], ["Named workspace", "1"])
        self.assertEqual([ws["name"] for ws in second["workspaces"]], ["21"])
        self.assertTrue(special["isSpecial"])
        self.assertEqual(
            {ws["name"]: ws["monitorName"] for ws in special["workspaces"]},
            {"special:scratchpad": "A", "special:qconsole": "B", "special:custom": "B"},
        )
        self.assertEqual(len(self.data["ordinary"]), 2)

    def test_shortcuts_follow_actual_bindings(self):
        special = self.data["grouped"][-1]["workspaces"]
        shortcuts = {ws["name"]: ws["shortcut"] for ws in special}
        self.assertEqual(shortcuts["special:scratchpad"], "Super+Alt+S")
        self.assertEqual(shortcuts["special:qconsole"], "Super+~")
        self.assertEqual(shortcuts["special:custom"], "")
        self.assertEqual(self.data["grouped"][0]["workspaces"][-1]["shortcut"], "Super+1")


if __name__ == "__main__":
    unittest.main()
