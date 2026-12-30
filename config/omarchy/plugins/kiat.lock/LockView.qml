import QtQuick
import QtQuick.Effects
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: root

  property string backgroundPath: ""
  property string videoPosterPath: ""
  property int backgroundVersion: 0
  property string backgroundVersionPrefix: "v"
  property size wallpaperDecodeSize: Qt.size(0, 0)
  property bool fingerprintConfigured: false
  property bool fingerprintUnavailable: false
  property bool authenticatingPassword: false
  property string failureMessage: ""
  property int failedAttempts: 0
  property bool inputEnabled: true
  property bool loadBackground: true
  property string passwordText: ""
  property bool syncingPasswordText: false
  property bool viewReady: false

  readonly property string placeholderText: Commons.I18n.t("lock.enterPassword")
  readonly property int fieldWidth: 381
  readonly property int fieldHeight: 58
  readonly property int outlineThickness: 2
  readonly property int fieldFontSize: Math.round(Style.font.heading * 1.05)
  readonly property int passwordDotFontSize: Math.round(Style.font.heading * 1.33)
  readonly property int passwordDotLetterSpacing: Math.round(Style.font.heading * 0.19)
  readonly property real fingerprintReserve: fingerprintConfigured ? Math.round(fingerprintIcon.implicitWidth + 12) : 0
  readonly property real passwordDotScale: dotMetrics.advanceWidth > 0
    ? Math.min(1, (passwordInput.width - 4) / dotMetrics.advanceWidth)
    : 1
  readonly property bool showPasswordCursor: inputEnabled && !authenticatingPassword && failureMessage.length === 0
  readonly property bool errorState: failureMessage.length > 0

  // Afterglow Calm Night palette
  readonly property color bgColor: "#08101f"
  readonly property color inkColor: "#eef2ff"
  readonly property color softColor: "#a9b4d6"
  readonly property color dimColor: "#6f7ba3"
  readonly property color faintColor: "#2d3757"
  readonly property color mintColor: "#8ef0c4"
  readonly property color amberColor: "#ffd166"
  readonly property color coralColor: "#ff8fa3"
  readonly property color skyColor: "#67d8ff"
  readonly property color violetColor: "#bfa6ff"
  readonly property color inputFill: Qt.rgba(15 / 255, 23 / 255, 42 / 255, 0.85)

  readonly property color inputBorderColor: errorState ? Commons.Color.lock.borderError : root.mintColor

  // Ambient weather & settings state (read-only from existing Afterglow cache)
  property date nowDate: new Date()
  property var weatherData: null
  property var geoData: null
  property string fetchedAtIso: ""
  property string homeZone: "UTC"
  property string homeName: "UTC"
  property bool weatherEnabled: true
  property int localOffsetMinutes: -new Date().getTimezoneOffset()
  property int homeOffsetMinutes: -new Date().getTimezoneOffset()
  property bool zoneOffsetsResolved: false
  property string resolvedCountryName: ""

  readonly property var conditionsMap: ({
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Icy fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Showers", 82: "Heavy showers",
    85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm, hail", 99: "Thunderstorm, hail"
  })

  readonly property var currentWeather: weatherData && weatherData.current ? weatherData.current : null
  readonly property bool hasWeather: weatherEnabled && currentWeather !== null && currentWeather.temperature_2m !== undefined
  readonly property string displayZone: (geoData && geoData.timezone) ? String(geoData.timezone) : ((weatherData && weatherData.timezone) ? String(weatherData.timezone) : "")
  readonly property string cityText: (geoData && geoData.name) ? String(geoData.name).toUpperCase() : formatWeekday(nowDate, localOffsetMinutes).toUpperCase()
  readonly property string countryText: {
    if (!geoData || !geoData.country) return ""
    if (resolvedCountryName.length > 0) return resolvedCountryName.toUpperCase()
    return String(geoData.country).trim().toUpperCase()
  }
  readonly property string dateLineText: {
    var d = formatLongDate(nowDate, localOffsetMinutes).toUpperCase()
    return countryText.length > 0 ? (countryText + "  ·  " + d) : d
  }
  readonly property string clockText: {
    var hhmm = formatTime(nowDate, localOffsetMinutes)
    if (!Style.reduceMotion && nowDate.getSeconds() % 2 === 1) {
      return hhmm.replace(":", " ")
    }
    return hhmm
  }
  readonly property int localHour: formatHour(nowDate, localOffsetMinutes)
  readonly property var isDayValue: (hasWeather && currentWeather.is_day !== undefined) ? (currentWeather.is_day === 1) : null
  readonly property var clockGradient: clockTones(localHour, isDayValue)
  readonly property int tempRounded: hasWeather ? Math.round(Number(currentWeather.temperature_2m)) : 0
  readonly property int feelsRounded: (hasWeather && currentWeather.apparent_temperature !== undefined) ? Math.round(Number(currentWeather.apparent_temperature)) : tempRounded
  readonly property string tempText: hasWeather ? (tempRounded + "°") : ""
  readonly property color tempColor: hasWeather ? heatColor(Number(currentWeather.temperature_2m)) : dimColor
  readonly property string conditionText: {
    if (!hasWeather) return ""
    var code = Number(currentWeather.weather_code)
    return String(conditionsMap[code] || "Rain").toUpperCase()
  }
  readonly property bool weatherStale: {
    if (!fetchedAtIso) return false
    var ms = Date.parse(fetchedAtIso)
    if (isNaN(ms)) return false
    return (nowDate.getTime() - ms) > (2 * 60 * 60 * 1000)
  }
  readonly property string staleStamp: {
    if (!fetchedAtIso) return ""
    var ms = Date.parse(fetchedAtIso)
    if (isNaN(ms)) return ""
    return formatTime(new Date(ms), localOffsetMinutes)
  }
  readonly property string homeTimeText: formatTime(nowDate, homeOffsetMinutes)
  readonly property string homeDiffText: formatZoneDiff(localOffsetMinutes, homeOffsetMinutes)

  readonly property int heroClockSize: Math.max(64, Math.min(132, Math.round(Math.min(width * 0.11, height * 0.15))))
  readonly property int cityFontSize: Math.max(18, Math.min(30, Math.round(heroClockSize * 0.24)))
  readonly property int metaFontSize: Math.max(12, Math.min(16, Math.round(heroClockSize * 0.135)))

  // Gentle ambient star specks (fixed normalized positions)
  readonly property var starSpecs: [
    { x: 0.08, y: 0.15, mark: "+", phase: 0.0 },
    { x: 0.14, y: 0.42, mark: "·", phase: 1.4 },
    { x: 0.18, y: 0.72, mark: "·", phase: 2.8 },
    { x: 0.27, y: 0.24, mark: "·", phase: 4.1 },
    { x: 0.74, y: 0.12, mark: "·", phase: 0.9 },
    { x: 0.84, y: 0.22, mark: "·", phase: 2.2 },
    { x: 0.91, y: 0.58, mark: "+", phase: 3.5 },
    { x: 0.79, y: 0.76, mark: "·", phase: 5.0 },
    { x: 0.62, y: 0.18, mark: "·", phase: 1.9 },
    { x: 0.38, y: 0.79, mark: "·", phase: 3.1 }
  ]

  signal submitPassword(string password)
  signal passwordTextEdited(string password)
  signal clearFailureRequested()
  signal wakeRequested()

  function forcePasswordFocus() {
    passwordInput.forceActiveFocus()
  }

  function clearPassword() {
    passwordTextEdited("")
  }

  function dropsAutoRepeat(key) {
    return key !== Qt.Key_Backspace && key !== Qt.Key_Delete
  }

  function syncPasswordText() {
    if (passwordInput.text === passwordText) return
    syncingPasswordText = true
    passwordInput.text = passwordText
    syncingPasswordText = false
  }

  function restorePasswordFocus() {
    if (inputEnabled && passwordInput.enabled && !passwordInput.activeFocus) forcePasswordFocus()
  }

  function shiftedDate(date, offsetMinutes) {
    return new Date(date.getTime() + offsetMinutes * 60000)
  }

  function formatTime(date, offsetMinutes) {
    var d = shiftedDate(date, offsetMinutes)
    var hh = d.getUTCHours()
    var mm = d.getUTCMinutes()
    return (hh < 10 ? "0" : "") + hh + ":" + (mm < 10 ? "0" : "") + mm
  }

  function formatHour(date, offsetMinutes) {
    return shiftedDate(date, offsetMinutes).getUTCHours()
  }

  function formatWeekday(date, offsetMinutes) {
    var days = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    return days[shiftedDate(date, offsetMinutes).getUTCDay()]
  }

  function formatLongDate(date, offsetMinutes) {
    var d = shiftedDate(date, offsetMinutes)
    var days = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    var months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    var dd = d.getUTCDate()
    return days[d.getUTCDay()] + " " + (dd < 10 ? "0" : "") + dd + " " + months[d.getUTCMonth()]
  }

  function formatZoneDiff(localOff, targetOff) {
    var diff = targetOff - localOff
    if (diff === 0) return "same time"
    var abs = Math.abs(diff)
    var h = Math.floor(abs / 60)
    var m = abs % 60
    var span = h > 0 ? (h + "h" + (m > 0 ? (m < 10 ? "0" : "") + m : "")) : (m + "m")
    return span + (diff > 0 ? " ahead" : " behind")
  }

  function refreshZoneInfo() {
    var lz = root.displayZone || ""
    var hz = root.homeZone || "UTC"
    var cc = (root.geoData && root.geoData.country) ? String(root.geoData.country).trim().toUpperCase() : ""
    zoneInfoProcess.command = [
      "python3", "-c",
      "import datetime,json,sys\n"
      + "from zoneinfo import ZoneInfo\n"
      + "lz,hz,cc=sys.argv[1],sys.argv[2],sys.argv[3]\n"
      + "now=datetime.datetime.now(datetime.timezone.utc)\n"
      + "def off(z):\n"
      + "  try:\n"
      + "    return int(round(now.astimezone(ZoneInfo(z) if z else None).utcoffset().total_seconds()/60))\n"
      + "  except Exception:\n"
      + "    return int(round(now.astimezone().utcoffset().total_seconds()/60))\n"
      + "cname=''\n"
      + "if len(cc)==2:\n"
      + "  try:\n"
      + "    for line in open('/usr/share/zoneinfo/iso3166.tab',encoding='utf-8'):\n"
      + "      if line.startswith(cc+'\\t'):\n"
      + "        cname=line.split('\\t',1)[1].strip(); break\n"
      + "  except Exception: pass\n"
      + "print(json.dumps({'local':off(lz),'home':off(hz),'country':cname}))\n",
      lz, hz, cc
    ]
    if (!zoneInfoProcess.running) zoneInfoProcess.running = true
  }

  function lerpColor(c1, c2, t) {
    var f = Math.max(0, Math.min(1, t))
    return Qt.rgba(c1.r + (c2.r - c1.r) * f, c1.g + (c2.g - c1.g) * f, c1.b + (c2.b - c1.b) * f, 1)
  }

  function heatColor(value) {
    var stops = [
      { v: -5, c: Qt.color("#9cc9ff") },
      { v: 10, c: Qt.color("#7ee8d6") },
      { v: 20, c: Qt.color("#a8e97f") },
      { v: 26, c: Qt.color("#ffd166") },
      { v: 31, c: Qt.color("#ffab5e") },
      { v: 37, c: Qt.color("#ff6b6b") }
    ]
    var low = stops[0]
    for (var i = 1; i < stops.length; i++) {
      var high = stops[i]
      if (value <= high.v) {
        var span = high.v - low.v
        return lerpColor(low.c, high.c, span > 0 ? (value - low.v) / span : 0)
      }
      low = high
    }
    return stops[stops.length - 1].c
  }

  function clockTones(hour, isDay) {
    if (hour >= 5 && hour < 8) return [Qt.color("#ffd3a8"), Qt.color("#ffa1b8")]
    if (hour >= 17 && hour < 20) return [Qt.color("#ffc078"), Qt.color("#ff8aa8")]
    var day = isDay !== null ? isDay : (hour >= 8 && hour < 17)
    if (day) return [Qt.color("#fff1c2"), Qt.color("#ffffff")]
    return [Qt.color("#cdbfff"), Qt.color("#9cc4ff")]
  }

  function parseWeatherCache(raw) {
    try {
      var data = JSON.parse(String(raw || ""))
      if (!data || typeof data !== "object") return
      root.geoData = data.geo && typeof data.geo === "object" ? data.geo : null
      root.weatherData = data.weather && typeof data.weather === "object" ? data.weather : null
      root.fetchedAtIso = data.fetched_at ? String(data.fetched_at) : ""
      if (root.weatherData && root.weatherData.utc_offset_seconds !== undefined && !root.zoneOffsetsResolved) {
        root.localOffsetMinutes = Math.round(Number(root.weatherData.utc_offset_seconds) / 60)
      }
      Qt.callLater(refreshZoneInfo)
    } catch (e) {
      root.geoData = null
      root.weatherData = null
      root.fetchedAtIso = ""
    }
  }

  function parseAmbientSettings(raw) {
    try {
      var data = JSON.parse(String(raw || ""))
      if (!data || typeof data !== "object") return
      if (typeof data.home_zone === "string" && data.home_zone.length > 0) root.homeZone = data.home_zone
      if (typeof data.home_name === "string" && data.home_name.length > 0) root.homeName = data.home_name
      if (typeof data.weather_enabled === "boolean") root.weatherEnabled = data.weather_enabled
      Qt.callLater(refreshZoneInfo)
    } catch (e) {
      // Keep defaults
    }
  }

  onPasswordTextChanged: syncPasswordText()
  onLoadBackgroundChanged: {
    if (loadBackground) {
      root.nowDate = new Date()
      weatherFile.reload()
      settingsFile.reload()
    }
  }
  onFailedAttemptsChanged: {
    if (!viewReady) return
    if (failedAttempts > 0 && !Style.reduceMotion) {
      shakeAnimation.restart()
    } else {
      shakeAnimation.stop()
      shakeTransform.x = 0
    }
  }
  onInputEnabledChanged: {
    if (inputEnabled) Qt.callLater(forcePasswordFocus)
  }

  Window.onActiveFocusItemChanged: Qt.callLater(restorePasswordFocus)
  Component.onCompleted: {
    viewReady = true
    syncPasswordText()
    if (inputEnabled) Qt.callLater(forcePasswordFocus)
  }

  FileView {
    id: weatherFile
    path: Quickshell.env("HOME") + "/.cache/omarchy/ambient-weather.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.parseWeatherCache(text())
    onLoadFailed: root.parseWeatherCache("")
  }

  FileView {
    id: settingsFile
    path: Quickshell.env("HOME") + "/.config/omarchy/ambient/settings.json"
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: root.parseAmbientSettings(text())
    onLoadFailed: {}
  }

  Timer {
    interval: 1000
    running: root.loadBackground
    repeat: true
    triggeredOnStart: true
    onTriggered: root.nowDate = new Date()
  }

  Timer {
    interval: 60000
    running: root.loadBackground
    repeat: true
    onTriggered: root.refreshZoneInfo()
  }

  Process {
    id: zoneInfoProcess
    stdout: StdioCollector {
      onStreamFinished: {
        try {
          var parsed = JSON.parse(String(text || "").trim())
          if (typeof parsed.local === "number") root.localOffsetMinutes = parsed.local
          if (typeof parsed.home === "number") root.homeOffsetMinutes = parsed.home
          if (typeof parsed.country === "string") root.resolvedCountryName = parsed.country
          root.zoneOffsetsResolved = true
        } catch (e) {}
      }
    }
  }

  TextMetrics {
    id: dotMetrics
    font.family: Style.font.family
    font.pixelSize: root.passwordDotFontSize
    font.letterSpacing: root.passwordDotLetterSpacing
    text: "●".repeat(passwordInput.text.length)
  }

  // Solid Afterglow Calm Night canvas
  Rectangle {
    anchors.fill: parent
    color: root.bgColor

    // Subtle ambient star specks
    Repeater {
      model: root.starSpecs
      delegate: Text {
        required property var modelData
        x: Math.round(root.width * modelData.x)
        y: Math.round(root.height * modelData.y)
        text: modelData.mark
        color: modelData.mark === "+" ? "#5b5f9c" : root.faintColor
        font.family: Style.font.family
        font.pixelSize: 16
        opacity: Style.reduceMotion ? 0.45 : (0.28 + 0.4 * ((Math.sin(root.nowDate.getTime() / 2500.0 + modelData.phase) + 1) / 2))
      }
    }

    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      onClicked: { root.wakeRequested(); root.forcePasswordFocus() }
      onPositionChanged: root.wakeRequested()
    }

    // Main centerpiece: city/date + local time + temperature
    Column {
      id: heroColumn
      anchors.horizontalCenter: parent.horizontalCenter
      anchors.verticalCenter: parent.verticalCenter
      anchors.verticalCenterOffset: -Math.round(root.height * 0.06)
      spacing: Math.round(root.heroClockSize * 0.14)

      // City name with Afterglow horizontal gradient
      Item {
        width: cityTextItem.implicitWidth
        height: cityTextItem.implicitHeight
        anchors.horizontalCenter: parent.horizontalCenter

        Text {
          id: cityTextItem
          textFormat: Text.PlainText
          text: root.cityText
          color: "#ffffff"
          visible: false
          layer.enabled: true
          font.family: Style.font.family
          font.pixelSize: root.cityFontSize
          font.bold: true
          font.letterSpacing: Math.round(root.cityFontSize * 0.22)
        }

        Rectangle {
          id: cityGrad
          anchors.fill: cityTextItem
          visible: false
          layer.enabled: true
          gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: root.coralColor }
            GradientStop { position: 0.25; color: root.amberColor }
            GradientStop { position: 0.5; color: root.mintColor }
            GradientStop { position: 0.75; color: root.skyColor }
            GradientStop { position: 1.0; color: root.violetColor }
          }
        }

        MultiEffect {
          anchors.fill: cityTextItem
          source: cityGrad
          maskEnabled: true
          maskSource: cityTextItem
        }
      }

      // Country · Weekday DD Month
      Text {
        textFormat: Text.PlainText
        anchors.horizontalCenter: parent.horizontalCenter
        text: root.dateLineText
        color: root.softColor
        font.family: Style.font.family
        font.pixelSize: root.metaFontSize
        font.letterSpacing: 1.8
      }

      // Small spacer
      Item { width: 1; height: Math.round(root.heroClockSize * 0.10) }

      // Clock and Temperature side-by-side
      Row {
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: Math.round(root.heroClockSize * 0.55)

        // Local time with time-of-day vertical gradient
        Item {
          width: clockMask.implicitWidth
          height: clockMask.implicitHeight
          anchors.top: parent.top

          Text {
            id: clockMask
            textFormat: Text.PlainText
            text: root.clockText
            color: "#ffffff"
            visible: false
            layer.enabled: true
            font.family: Style.font.family
            font.pixelSize: root.heroClockSize
            font.bold: true
            font.letterSpacing: 2
          }

          Rectangle {
            id: clockGrad
            anchors.fill: clockMask
            visible: false
            layer.enabled: true
            gradient: Gradient {
              GradientStop { position: 0.0; color: root.clockGradient[0] }
              GradientStop { position: 1.0; color: root.clockGradient[1] }
            }
          }

          MultiEffect {
            anchors.fill: clockMask
            source: clockGrad
            maskEnabled: true
            maskSource: clockMask
          }
        }

        // Current temperature + concise condition caption
        Column {
          visible: root.hasWeather
          anchors.top: parent.top
          spacing: 4

          Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 2

            Item {
              width: tempMask.implicitWidth
              height: tempMask.implicitHeight

              Text {
                id: tempMask
                textFormat: Text.PlainText
                text: root.tempText
                color: "#ffffff"
                visible: false
                layer.enabled: true
                font.family: Style.font.family
                font.pixelSize: root.heroClockSize
                font.bold: true
              }

              Rectangle {
                id: tempGrad
                anchors.fill: tempMask
                visible: false
                layer.enabled: true
                gradient: Gradient {
                  GradientStop { position: 0.0; color: root.tempColor }
                  GradientStop { position: 1.0; color: root.lerpColor(root.tempColor, root.inkColor, 0.4) }
                }
              }

              MultiEffect {
                anchors.fill: tempMask
                source: tempGrad
                maskEnabled: true
                maskSource: tempMask
              }
            }

            Text {
              textFormat: Text.PlainText
              text: "C"
              color: root.tempColor
              font.family: Style.font.family
              font.pixelSize: Math.max(16, Math.round(root.heroClockSize * 0.24))
              font.bold: true
              anchors.top: parent.top
              anchors.topMargin: Math.round(root.heroClockSize * 0.14)
            }
          }

          Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 0

            Text {
              textFormat: Text.PlainText
              text: root.conditionText
              color: root.tempColor
              font.family: Style.font.family
              font.pixelSize: root.metaFontSize
              font.bold: true
            }
            Text {
              textFormat: Text.PlainText
              text: "  feels "
              color: root.dimColor
              font.family: Style.font.family
              font.pixelSize: root.metaFontSize
            }
            Text {
              textFormat: Text.PlainText
              text: root.feelsRounded + "°"
              color: root.inkColor
              font.family: Style.font.family
              font.pixelSize: root.metaFontSize
              font.bold: true
            }
            Text {
              visible: root.weatherStale && root.staleStamp.length > 0
              textFormat: Text.PlainText
              text: "  · saved " + root.staleStamp
              color: root.amberColor
              font.family: Style.font.family
              font.pixelSize: root.metaFontSize
            }
          }
        }
      }
    }

    // Bottom stack: optional fingerprint warning + password box + home time footer
    Column {
      id: bottomStack
      anchors.bottom: parent.bottom
      anchors.bottomMargin: Math.max(36, Math.round(root.height * 0.065))
      anchors.horizontalCenter: parent.horizontalCenter
      spacing: 12

      Text {
        objectName: "fingerprintUnavailableNotice"
        textFormat: Text.PlainText
        anchors.horizontalCenter: parent.horizontalCenter
        visible: root.fingerprintConfigured && root.fingerprintUnavailable
        text: Commons.I18n.t("lock.fingerprintUnavailable")
        color: Commons.Color.lock.textError
        font.family: Style.font.family
        font.pixelSize: Style.font.heading
        font.italic: true
        horizontalAlignment: Text.AlignHCenter
      }

      Rectangle {
        id: inputField
        width: root.fieldWidth
        height: root.fieldHeight
        anchors.horizontalCenter: parent.horizontalCenter
        color: root.inputFill
        border.color: root.inputBorderColor
        border.width: root.outlineThickness
        readonly property real borderTop: border.width
        readonly property real borderRight: border.width
        readonly property real borderBottom: border.width
        readonly property real borderLeft: border.width
        radius: Math.max(6, Style.cornerRadius)
        clip: true

        transform: Translate {
          id: shakeTransform

          SequentialAnimation on x {
            id: shakeAnimation
            running: false
            NumberAnimation { to: -14; duration: Style.duration(45); easing.type: Easing.OutQuad }
            NumberAnimation { to: 12; duration: Style.duration(65); easing.type: Easing.InOutSine }
            NumberAnimation { to: -8; duration: Style.duration(55); easing.type: Easing.InOutSine }
            NumberAnimation { to: 4; duration: Style.duration(45); easing.type: Easing.InOutSine }
            NumberAnimation { to: 0; duration: Style.duration(40); easing.type: Easing.OutQuad }
          }
        }

        TextInput {
          id: passwordInput
          anchors.fill: parent
          anchors.topMargin: inputField.borderTop
          anchors.rightMargin: inputField.borderRight + 18 + root.fingerprintReserve
          anchors.bottomMargin: inputField.borderBottom
          anchors.leftMargin: inputField.borderLeft + 18 + root.fingerprintReserve
          verticalAlignment: TextInput.AlignVCenter
          horizontalAlignment: TextInput.AlignHCenter
          activeFocusOnPress: true
          clip: true
          enabled: root.inputEnabled && !root.authenticatingPassword
          readOnly: root.authenticatingPassword
          echoMode: TextInput.Password
          passwordCharacter: "\u25CF"
          passwordMaskDelay: 0
          color: root.inkColor
          selectionColor: Commons.Color.lock.selection
          selectedTextColor: root.inkColor
          font.family: Style.font.family
          font.pixelSize: text.length > 0 ? Math.max(1, Math.floor(root.passwordDotFontSize * root.passwordDotScale)) : root.fieldFontSize
          font.letterSpacing: text.length > 0 ? root.passwordDotLetterSpacing * root.passwordDotScale : 0
          cursorVisible: activeFocus && root.showPasswordCursor && text.length > 0
          cursorDelegate: Rectangle {
            width: 2
            color: root.inkColor
            visible: passwordInput.cursorVisible
          }

          onTextChanged: {
            if (!root.syncingPasswordText) root.passwordTextEdited(text)
            if (text.length > 0) root.wakeRequested()
            if (text.length > 0 && root.failureMessage.length > 0) root.clearFailureRequested()
          }

          onAccepted: {
            var submitted = root.passwordText
            root.passwordTextEdited("")
            if (submitted.length > 0) root.submitPassword(submitted)
          }

          Keys.onPressed: function(event) {
            root.wakeRequested()
            if (event.isAutoRepeat && root.dropsAutoRepeat(event.key)) {
              event.accepted = true
              return
            }
            if (event.key === Qt.Key_Escape || (event.modifiers & Qt.ControlModifier && event.key === Qt.Key_U)) {
              root.passwordTextEdited("")
              event.accepted = true
            }
          }
        }

        Text {
          textFormat: Text.PlainText
          anchors.fill: passwordInput
          text: root.authenticatingPassword ? Commons.I18n.t("lock.checking") : (root.failureMessage.length > 0 ? root.failureMessage : root.placeholderText)
          visible: passwordInput.text.length === 0
          color: root.authenticatingPassword ? root.inkColor : (root.failureMessage.length > 0 ? Commons.Color.lock.textError : root.softColor)
          font.family: Style.font.family
          font.pixelSize: root.fieldFontSize
          font.italic: !root.authenticatingPassword && root.failureMessage.length > 0
          horizontalAlignment: Text.AlignHCenter
          verticalAlignment: Text.AlignVCenter
          elide: Text.ElideRight
        }

        Text {
          id: fingerprintIcon
          objectName: "fingerprintIndicator"
          textFormat: Text.PlainText
          anchors.right: parent.right
          anchors.rightMargin: inputField.borderRight + 18
          anchors.verticalCenter: parent.verticalCenter
          visible: root.fingerprintConfigured
          text: root.fingerprintUnavailable ? "󰺱" : "󰈷"
          color: root.fingerprintUnavailable ? Commons.Color.lock.textError : root.softColor
          font.family: Style.font.family
          font.pixelSize: Math.round(root.fieldFontSize * 1.1)
          horizontalAlignment: Text.AlignHCenter
          verticalAlignment: Text.AlignVCenter
        }
      }

      // Subtle home time footer
      Row {
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 0

        Text {
          textFormat: Text.PlainText
          text: "HOME  "
          color: root.dimColor
          font.family: Style.font.family
          font.pixelSize: Math.max(12, Math.min(14, root.metaFontSize))
        }
        Text {
          textFormat: Text.PlainText
          text: root.homeName.toUpperCase() + "  "
          color: root.mintColor
          font.family: Style.font.family
          font.pixelSize: Math.max(12, Math.min(14, root.metaFontSize))
        }
        Text {
          textFormat: Text.PlainText
          text: root.homeTimeText
          color: root.mintColor
          font.family: Style.font.family
          font.pixelSize: Math.max(12, Math.min(14, root.metaFontSize))
          font.bold: true
        }
        Text {
          textFormat: Text.PlainText
          text: "  ·  " + root.homeDiffText
          color: root.dimColor
          font.family: Style.font.family
          font.pixelSize: Math.max(12, Math.min(14, root.metaFontSize))
        }
      }
    }
  }
}
