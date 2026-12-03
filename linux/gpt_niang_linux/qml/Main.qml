import QtQuick
import QtQuick.Window
import QtQuick.Controls
import GPTNiang.Model 1.0

Window {
    id: petWindow
    objectName: "petWindow"
    title: "GPT-Niang Pet"
    visible: true
    color: "transparent"
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus
    property bool previewVisible: false
    readonly property bool modelActive: preferences.modelEnabled && dragon.available
    readonly property real petHeight: (modelActive ? 320 : 230) * preferences.scale
    readonly property real characterCanvasWidth: Math.max(364, petHeight * (modelActive ? 1 : windowBackend.imageAspect) + 24)
    readonly property int canvasWidth: Math.ceil(Math.max(characterCanvasWidth, bubble.width + 16))
    readonly property int canvasHeight: Math.ceil(350 + petHeight + 16)
    width: canvasWidth
    height: canvasHeight
    minimumWidth: canvasWidth
    maximumWidth: canvasWidth
    minimumHeight: canvasHeight
    maximumHeight: canvasHeight
    property bool bubbleVisible: false

    function updateInputMask() {
        if (dragon.available && character.width > 0) {
            const targetX = bubble.x + bubble.join.x
            const targetY = bubble.y + bubble.join.y
            dragon.setPointTarget((targetX-character.x)/character.width*1280-150,
                                  (targetY-character.y)/character.height*1280-220)
        }
        windowBackend.updateMask(character.x, character.y, character.width, character.height,
                                 bubbleVisible ? bubble.windowEllipses : [])
    }
    onWidthChanged: maskTimer.restart()
    onHeightChanged: maskTimer.restart()
    onBubbleVisibleChanged: maskTimer.restart()
    Component.onCompleted: maskTimer.start()
    Timer { id: maskTimer; interval: 0; onTriggered: petWindow.updateInputMask() }

    Connections {
        target: dragon
        function onChanged() {
            if (dragon.motion === "point") petWindow.bubbleVisible = true
            maskTimer.restart()
        }
    }
    Connections {
        target: windowBackend
        function onDragStarted() { if (petWindow.modelActive) dragon.play("carried") }
        function onDragEnded() { if (petWindow.modelActive) dragon.play("land") }
        function onPetClicked() {
            if (petWindow.modelActive) dragon.play("poke")
            petWindow.bubbleVisible = !petWindow.bubbleVisible
            if (petWindow.bubbleVisible) {
                quota.ensureFresh()
                preferences.nextQuote()
            }
        }
    }
    Connections {
        target: preferences
        function onModelPreviewRequested() {
            petWindow.previewVisible = true
            modelPreview.raise()
            modelPreview.requestActivate()
        }
        function onSettingsRequested() {
            settingsWindow.show()
            settingsWindow.raise()
            settingsWindow.requestActivate()
        }
        function onChanged() { maskTimer.restart() }
    }

    QuotaBubble {
        id: bubble
        objectName: "quotaBubble"
        visible: petWindow.bubbleVisible
        z: 1
        width: Math.min(440, Math.max(300, petWindow.Screen.width - 16))
        height: Math.min(312, origin.y - 54)
        origin: Qt.point(character.x + character.width * (petWindow.modelActive ? 0.59 : 0.80),
                         character.y + character.height * (petWindow.modelActive ? 0.205 : 0) - 6)
        x: Math.round(Math.max(8, Math.min(petWindow.width - width - 8, origin.x + 48 - width * 0.70)))
        y: Math.round(Math.max(8, origin.y - join.y - 68))
        onCloseRequested: petWindow.bubbleVisible = false
        onWindowEllipsesChanged: maskTimer.restart()
    }

    Item {
        id: character
        objectName: "character"
        height: petWindow.petHeight
        width: height * (petWindow.modelActive ? 1 : windowBackend.imageAspect)
        x: Math.round((petWindow.characterCanvasWidth - width) / 2)
        y: 350
        onWidthChanged: maskTimer.restart()
        onHeightChanged: maskTimer.restart()
        Image {
            anchors.fill: parent
            visible: !petWindow.modelActive
            source: preferences.characterUrl
            sourceSize.height: Math.ceil(height * petWindow.Screen.devicePixelRatio)
            fillMode: Image.PreserveAspectFit
            smooth: true
            opacity: windowBackend.pressed ? 0.88 : 1.0
        }
        DragonModel {
            id: dragon
            objectName: "dragonRenderer"
            sampleWidth: modelPreview.sampleWidth
            anchors.fill: parent
            active: petWindow.modelActive || (petWindow.previewVisible && available)
            visible: petWindow.modelActive
        }
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            preventStealing: true
            hoverEnabled: true
            onPressed: function(mouse) {
                if (mouse.button === Qt.RightButton) {
                    windowBackend.cancelPointer()
                    contextMenu.popup()
                } else windowBackend.pointerPress(mouse.x, mouse.y)
            }
            onPositionChanged: function(mouse) {
                if (petWindow.modelActive) dragon.lookAt((mouse.x / width - 0.5) * 2, (mouse.y / height - 0.4) * 2)
                if (pressedButtons & Qt.LeftButton) windowBackend.pointerMove(mouse.x, mouse.y)
            }
            onExited: dragon.lookAt(0, 0)
            onReleased: function(mouse) { if (mouse.button === Qt.LeftButton) windowBackend.pointerRelease() }
            onCanceled: windowBackend.cancelPointer()
            onDoubleClicked: if (petWindow.modelActive) dragon.play("pet")
        }
    }

    ModelPreview {
        id: modelPreview
        controller: dragon
        visible: petWindow.previewVisible
        onClosing: petWindow.previewVisible = false
    }

    Menu {
        id: contextMenu
        popupType: Popup.Window
        MenuItem { text: petWindow.bubbleVisible ? "收起额度" : "查看额度"; onTriggered: { petWindow.bubbleVisible = !petWindow.bubbleVisible; if (petWindow.bubbleVisible) quota.ensureFresh() } }
        MenuItem { text: "刷新额度"; enabled: !quota.busy; onTriggered: { petWindow.bubbleVisible = true; quota.manualRefresh() } }
        MenuItem { text: "换一句话"; onTriggered: { preferences.nextQuote(); petWindow.bubbleVisible = true } }
        MenuItem { text: "模型与动作预览…"; onTriggered: { petWindow.previewVisible = true; modelPreview.raise(); modelPreview.requestActivate() } }
        MenuSeparator {}
        Menu {
            title: "角色尺寸"
            MenuItem { text: "80%"; onTriggered: preferences.setScale(0.8) }
            MenuItem { text: "100%"; onTriggered: preferences.setScale(1.0) }
            MenuItem { text: "140%"; onTriggered: preferences.setScale(1.4) }
        }
        MenuItem { text: "设置…"; onTriggered: preferences.showSettings() }
        MenuSeparator {}
        MenuItem { text: "退出"; onTriggered: Qt.quit() }
    }

    SettingsWindow { id: settingsWindow }
}
