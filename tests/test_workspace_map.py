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
const monitorA = {name: "A", description: "First"};
const monitorB = {name: "B", description: "Second"};
const workspaces = [
    {id: 1, name: "1", monitor: monitorA},
    {id: -1, name: "Named workspace", monitor: monitorA},
    {id: -1, name: "special:scratchpad", monitor: monitorA},
    {id: -1, name: "special:qconsole", monitor: monitorB},
    {id: -1, name: "special:custom", monitor: monitorB},
    {id: 21, name: "21", monitor: monitorB}
];
monitorA.activeWorkspace = workspaces[1];
monitorB.activeWorkspace = workspaces[5];
const hyprland = {
    monitors: {values: [monitorA, monitorB]},
    workspaces: {values: workspaces},
    toplevels: {values: workspaces.map(ws => ({title: "on " + ws.name, workspace: ws}))}
};
const grouped = model.buildWorkspaceData(hyprland, {}, shortcuts);
hyprland.workspaces.values = workspaces.filter(ws => !ws.name.startsWith("special:"));
const ordinary = model.buildWorkspaceData(hyprland, {}, shortcuts);
const displays = [
    {name: "Right", x: 1920, y: 0},
    {name: "BelowLeft", x: -1920, y: 1080},
    {name: "AboveLeft", x: -1920, y: -1080},
    {name: "Left", x: 0, y: 0},
    {name: "Unknown1"},
    {name: "Unknown2"}
];
const positioned = model.buildWorkspaceData(
    {monitors: {values: displays}, workspaces: {values: []}, toplevels: {values: []}}, {}, {}
);
model.recordWorkspace(model.workspaceTarget("2", "2"));
model.recordWorkspace(model.workspaceTarget("Google Workspace", "Google Workspace"));
const history = [model.stepBack(), model.stepForward()];
const webWindows = model.buildWorkspaceData({
    monitors: {values: [monitorA]},
    workspaces: {values: [workspaces[0]]},
    toplevels: {values: [
        ["chrome-mail.google.com__-Default", "Your Discord code - Gmail"],
        ["chrome-app.slack.com__client-Default", "Slack"]
    ].map(([initialClass, title]) => ({initialClass, title, workspace: workspaces[0]}))}
}, {}, {})[0].workspaces[0].windows;
console.log(JSON.stringify({grouped, ordinary, shortcuts, positioned, original: displays.map(m => m.name), history, webWindows}));
"""
        result = subprocess.run(
            ["node", "-e", script, str(MODEL)], check=True, capture_output=True, text=True
        )
        cls.data = json.loads(result.stdout)

    def test_special_workspaces_have_their_own_column(self):
        first, second, shared = self.data["grouped"]
        self.assertEqual([ws["name"] for ws in first["workspaces"]], ["1"])
        self.assertEqual([ws["name"] for ws in second["workspaces"]], ["21"])
        self.assertTrue(shared["isSpecial"])
        self.assertEqual(
            {ws["name"]: ws["monitorName"] for ws in shared["workspaces"]},
            {
                "Named workspace": "A",
                "special:scratchpad": "A",
                "special:qconsole": "B",
                "special:custom": "B",
            },
        )
        self.assertEqual(len(self.data["ordinary"]), 3)

    def test_workspaces_sharing_an_id_keep_their_own_windows(self):
        rows = [ws for column in self.data["grouped"] for ws in column["workspaces"]]
        for ws in rows:
            self.assertEqual([w["title"] for w in ws["windows"]], ["on " + ws["name"]])
        self.assertEqual({ws["name"] for ws in rows if ws["isActive"]}, {"Named workspace", "21"})

    def test_history_returns_through_named_workspaces(self):
        self.assertEqual(self.data["history"], [2, "name:Google Workspace"])

    def test_url_web_apps_are_named_by_host_not_window_title(self):
        self.assertEqual([w["primary"] for w in self.data["webWindows"]], ["Gmail", "app.slack.com"])

    def test_shortcuts_follow_actual_bindings(self):
        special = self.data["grouped"][-1]["workspaces"]
        shortcuts = {ws["name"]: ws["shortcut"] for ws in special}
        self.assertEqual(shortcuts["special:scratchpad"], "Super+Alt+S")
        self.assertEqual(shortcuts["special:qconsole"], "Super+~")
        self.assertEqual(shortcuts["special:custom"], "")
        self.assertEqual(self.data["grouped"][0]["workspaces"][-1]["shortcut"], "Super+1")

    def test_monitor_columns_follow_positions_without_changing_original_order(self):
        self.assertEqual(
            [monitor["name"] for monitor in self.data["positioned"]],
            ["AboveLeft", "BelowLeft", "Left", "Right", "Unknown1", "Unknown2"],
        )
        self.assertEqual(
            self.data["original"],
            ["Right", "BelowLeft", "AboveLeft", "Left", "Unknown1", "Unknown2"],
        )


if __name__ == "__main__":
    unittest.main()
