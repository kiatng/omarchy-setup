import QtQuick
import Quickshell
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "local.google-workspace"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Commons.Translations {
    id: strings
    directory: Qt.resolvedUrl("i18n")
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰇮"
    tooltipText: strings.t("launcher.open")
    Accessible.name: tooltipText

    onPressed: function(mouseButton) {
      if (mouseButton !== Qt.LeftButton)
        return
      var win = root.QsWindow ? root.QsWindow.window : null
      var screenName = win && win.screen ? String(win.screen.name || "") : ""
      if (screenName === "" && root.bar && typeof root.bar.slotScreenName === "function")
        screenName = String(root.bar.slotScreenName(root) || "")
      var scriptPath = decodeURIComponent(Qt.resolvedUrl("launch.sh").toString().replace(/^file:\/\//, ""))
      var args = ["bash", scriptPath]
      if (screenName !== "")
        args.push(screenName)
      Quickshell.execDetached(args)
    }
  }
}
