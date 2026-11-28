import QtQuick
import QtMultimedia
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

ShellRoot {
  id: root

  readonly property string directory: Quickshell.env("SCOTTLAND_CAPTURE_WEBCAM_DIR")
  readonly property var config: JSON.parse(Quickshell.env("SCOTTLAND_CAPTURE_WEBCAM"))
  readonly property var output: Quickshell.screens.find(screen => screen.name === config.output)
  property var listedDevices: []
  property bool selected: false
  property bool attachedToRecorder: false
  property bool receivedFrame: false
  property int sizeStep: 1

  Component.onCompleted: {
    listedDevices = devices.videoInputs
    cameraList.setText(JSON.stringify(listedDevices.map(device => device.description)))
  }

  onOutputChanged: if (selected && !output) Qt.quit()

  MediaDevices { id: devices }
  FileView { id: cameraList; path: root.directory + "/cameras" }
  FileView { id: ready; path: root.directory + "/ready" }
  FileView { id: attached; path: root.directory + "/attached" }
  FileView { id: choice; path: root.directory + "/choice"; printErrors: false }
  FileView { id: sizeChoice; path: root.directory + "/step"; printErrors: false }
  FileView { id: recorder; path: root.directory + "/recording"; printErrors: false }

  FileView {
    id: processStatus
    path: "/proc/" + root.config.launcher.pid + "/stat"
    printErrors: false
    onTextChanged: {
      const stat = text()
      const commandEnd = stat.lastIndexOf(")")
      if (commandEnd < 0) return
      const fields = stat.slice(commandEnd + 2).split(" ")
      if (fields.length < 20 || ["Z", "X", "x"].includes(fields[0]) || fields[19] !== root.recordingStart)
        Qt.quit()
    }
    onLoadFailed: Qt.quit()
  }

  property string recordingStart: config.launcher.started
  Timer {
    interval: 150
    running: true
    repeat: true
    onTriggered: {
      choice.reload()
      sizeChoice.reload()
      recorder.reload()
      if (processStatus.path) processStatus.reload()
    }
  }

  Connections {
    target: choice
    function onTextChanged() {
      const value = choice.text()
      if (root.selected || !/^\d+$/.test(value)) return
      const device = root.listedDevices[Number(value)]
      if (!device || !root.output) { Qt.quit(); return }
      camera.cameraDevice = device
      root.selected = true
      camera.start()
      frames.restart()
    }
  }

  Connections {
    target: sizeChoice
    function onTextChanged() {
      const value = sizeChoice.text()
      if (/^[012]$/.test(value)) root.sizeStep = Number(value)
    }
  }

  Connections {
    target: recorder
    function onTextChanged() {
      const text = recorder.text()
      if (root.attachedToRecorder || !/^\d+ \d+$/.test(text)) return
      const [pid, started] = text.split(" ")
      root.recordingStart = started
      processStatus.path = "/proc/" + pid + "/stat"
      root.attachedToRecorder = true
      attached.setText("attached")
    }
  }

  Timer { id: frames; interval: 1800; onTriggered: Qt.quit() }
  Timer {
    interval: 100
    running: surface.backingWindowVisible && root.receivedFrame
    onTriggered: ready.setText("ready")
  }

  CaptureSession {
    camera: Camera {
      id: camera
      onErrorOccurred: Qt.quit()
    }
    videoOutput: preview
  }

  PanelWindow {
    id: surface
    screen: root.output
    visible: root.receivedFrame && !!root.output
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "scottland-camera"
    mask: Region {}
    onClosed: Qt.quit()
    anchors { right: true; bottom: true }
    margins { right: root.config.right; bottom: root.config.bottom }
    implicitWidth: Math.floor(implicitHeight * 8 / 9)
    implicitHeight: root.config.heights[root.sizeStep]

    VideoOutput {
      id: preview
      anchors.fill: parent
      fillMode: VideoOutput.PreserveAspectCrop
      Connections {
        target: preview.videoSink
        function onVideoFrameChanged() {
          if (preview.videoSink.videoSize.width <= 0) return
          frames.restart()
          root.receivedFrame = true
        }
      }
    }
  }
}
