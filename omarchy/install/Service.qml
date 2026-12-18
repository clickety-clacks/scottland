import QtQuick
import Quickshell

// Omarchy 4.5 creates service instances only while the plugin is enabled.
Item {
  Component.onCompleted: Quickshell.execDetached([
    "xdg-terminal-exec", "--app-id=org.omarchy.terminal", "bash",
    decodeURIComponent(Qt.resolvedUrl("setup.sh").toString().replace(/^file:\/\//, ""))
  ])
}
