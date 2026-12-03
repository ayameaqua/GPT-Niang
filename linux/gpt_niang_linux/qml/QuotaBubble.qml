import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes

Item {
    id: bubble
    // The origin is beside the pet's head, in window coordinates.
    required property point origin
    signal closeRequested()

    readonly property point join: {
        const x = Math.max(width * 0.54, Math.min(width * 0.82, origin.x - bubble.x + 48))
        const dx = 2 * x / width - 1
        return Qt.point(x, height / 2 * (1 + Math.sqrt(1 - dx * dx)))
    }

    function bead(t, w, h) {
        const x = origin.x - bubble.x
        const y = origin.y - bubble.y
        return Qt.rect(Math.round(x + (join.x - x) * t - w / 2),
                       Math.round(y + (join.y - y) * t - h / 2), w, h)
    }

    readonly property var ellipses: [Qt.rect(0, 0, width, height),
                                     bead(0, 10, 9), bead(0.33, 17, 14), bead(0.67, 27, 22)]
    readonly property var windowEllipses: ellipses.map(r => Qt.rect(x + r.x, y + r.y, r.width, r.height))

    Repeater {
        model: bubble.ellipses
        delegate: Shape {
            id: oval
            required property rect modelData
            x: modelData.x
            y: modelData.y
            width: modelData.width
            height: modelData.height
            preferredRendererType: Shape.CurveRenderer
            containsMode: Shape.FillContains
            ShapePath {
                strokeColor: "#aa9dbd"
                strokeWidth: 1.5
                fillColor: "#fcfaff"
                PathAngleArc {
                    centerX: oval.width / 2
                    centerY: oval.height / 2
                    radiusX: (oval.width - 1.5) / 2
                    radiusY: (oval.height - 1.5) / 2
                    startAngle: 0
                    sweepAngle: 360
                }
            }
            MouseArea {
                anchors.fill: parent
                containmentMask: oval
                acceptedButtons: Qt.AllButtons
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: 24
        anchors.bottomMargin: 22
        spacing: 3

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: false
            Layout.preferredWidth: bubble.width * 0.51
            spacing: 8
            Label {
                text: "Codex 额度"
                font.pixelSize: 18
                font.bold: true
                color: "#3e3353"
            }
            Label {
                Layout.fillWidth: true
                text: quota.planLabel
                textFormat: Text.PlainText
                horizontalAlignment: Text.AlignRight
                elide: Text.ElideRight
                font.pixelSize: 12
                color: "#675977"
            }
            RoundButton {
                objectName: "closeQuotaBubble"
                text: "×"
                Accessible.name: "关闭气泡"
                implicitWidth: 28
                implicitHeight: 28
                padding: 0
                font.pixelSize: 18
                onClicked: bubble.closeRequested()
                background: Rectangle {
                    radius: width / 2
                    color: parent.down ? "#dbd2e8" : parent.hovered ? "#e9e2f2" : "#f1edf6"
                }
                palette.buttonText: "#554464"
            }
        }

        Label {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: bubble.width * 0.68
            text: quota.status
            color: quota.stale ? "#865a25" : "#675d76"
            font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }

        ScrollView {
            id: quotaList
            objectName: "quotaList"
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: bubble.width * 0.77
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth
            contentHeight: rows.implicitHeight
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ColumnLayout {
                id: rows
                width: quotaList.availableWidth - (quotaList.effectiveScrollBarWidth || 0)
                spacing: 4
                Label {
                    visible: quota.windows.length === 0
                    text: quota.busy ? "正在向本机 Codex 读取…" : "暂无可显示额度\n请确认 Codex 使用 ChatGPT 账户登录。"
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    color: "#675d76"
                    font.pixelSize: 13
                }
                Repeater {
                    model: quota.windows
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 1
                        RowLayout {
                            Layout.fillWidth: true
                            Label {
                                Layout.fillWidth: true
                                text: modelData.label
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                font.pixelSize: 13
                                color: "#453951"
                            }
                            Label {
                                text: "剩余 " + modelData.remainingLabel
                                font.pixelSize: 13
                                font.bold: true
                                color: "#584577"
                            }
                        }
                        ProgressBar {
                            id: bar
                            Layout.fillWidth: true
                            implicitHeight: 5
                            padding: 0
                            from: 0
                            to: 100
                            value: modelData.remaining
                            background: Rectangle { implicitHeight: 5; radius: 2.5; color: "#e8e2ef" }
                            contentItem: Item {
                                Rectangle {
                                    width: parent.width * bar.visualPosition
                                    height: parent.height
                                    radius: height / 2
                                    color: modelData.freshness === "fresh" ? "#927aae" : "#aa8657"
                                }
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            text: (modelData.freshness === "expired" ? "已到重置时间，请刷新 · " : modelData.freshness === "stale" ? "旧数据 · " : "") + "重置 " + modelData.resetLabel
                            color: "#6c6378"
                            font.pixelSize: 10
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: false
            Layout.preferredWidth: bubble.width * (quoteLine.visible ? 0.63 : 0.51)
            spacing: 8
            Label {
                Layout.fillWidth: true
                text: "成功数据 " + quota.updatedLabel + "\n最近尝试 " + quota.attemptedLabel
                color: "#6c6378"
                font.pixelSize: 10
                wrapMode: Text.Wrap
            }
            Button {
                objectName: "refreshQuota"
                text: quota.busy ? "刷新中…" : "刷新"
                enabled: !quota.busy
                implicitHeight: 28
                leftPadding: 14
                rightPadding: 14
                onClicked: quota.manualRefresh()
                background: Rectangle {
                    radius: height / 2
                    color: !parent.enabled ? "#eeeaf3" : parent.down ? "#d9cce8" : parent.hovered ? "#e5dbee" : "#ede6f5"
                }
                palette.buttonText: "#57436c"
            }
        }
        Label {
            id: quoteLine
            visible: preferences.quotesEnabled && text.length > 0
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: bubble.width * 0.52
            text: preferences.quote
            textFormat: Text.PlainText
            color: "#72647f"
            font.pixelSize: 11
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }
    }
}
