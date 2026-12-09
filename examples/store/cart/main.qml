import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: root
    width: 480
    height: 460
    visible: true
    title: "NovaStore · Cart"

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 12

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            TextField {
                id: input
                objectName: "priceInput"
                Layout.fillWidth: true
                placeholderText: "输入价格，例如 19.9"
                validator: DoubleValidator { bottom: 0.01; top: 1e6; decimals: 2 }
            }

            Button {
                objectName: "addButton"
                text: "加入"
                enabled: input.acceptableInput
                onClicked: {
                    cart.add(Number(input.text))
                    input.text = ""
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: "transparent"
            border.color: "#d0d5dd"
            radius: 6

            ListView {
                id: list
                objectName: "cartList"
                anchors.fill: parent
                anchors.margins: 8
                clip: true
                model: cart.items
                spacing: 4
                delegate: Text {
                    required property var modelData
                    required property int index
                    text: (index + 1) + ".  ¥" + Number(modelData).toFixed(2)
                    font.pixelSize: 15
                }
            }

            Text {
                anchors.centerIn: parent
                visible: cart.items.length === 0
                text: "购物车是空的"
                color: "#98a2b3"
            }
        }

        Text {
            objectName: "totalLabel"
            text: "合计 ¥" + cart.total.toFixed(2) + "（含税 " + (cart.tax_rate * 100).toFixed(0) + "%）"
            font.pixelSize: 18
            font.bold: true
        }

        RowLayout {
            Layout.fillWidth: true

            Text {
                objectName: "countLabel"
                text: "共 " + cart.items.length + " 件"
                color: "#667085"
            }

            Item { Layout.fillWidth: true }

            Button {
                objectName: "resetButton"
                text: "重置"
                enabled: cart.items.length > 0
                onClicked: cart.reset()
            }
        }
    }
}
