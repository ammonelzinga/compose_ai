import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Dialogs 1.3
import QtQml 2.15
import Qt.labs.settings 1.1

import "metadata_manager.js" as MetadataManager
import "span_editor.js" as SpanEditor
import "model_panel.js" as ModelPanel
import "utils.js" as Utils

ApplicationWindow {
    id: root
    visible: true
    width: 1200
    height: 820
    title: "Music AI Tagger (MuseScore 4 Plugin Scaffold)"

    property var registry: {
        "global_categories": {
            "COMPOSER": [],
            "GENRE": [],
            "FORM": [],
            "ERA": [],
            "INSTRUMENTATION": []
        },
        "span_categories": {
            "TECHNIQUE": [],
            "SECTION": [],
            "HARMONY": [],
            "MOTIF": [],
            "RHYTHM": []
        }
    }

    property var metadata: MetadataManager.defaultMetadata("piece_001")
    property string selectedSpanId: ""
    property string selectedSpanParentId: ""
    property bool pipelineRunning: false
    property int historyLimit: 8

    function normalizePath(pathValue) {
        return (pathValue || "").replace(/\\/g, "/");
    }

    function nowStamp() {
        var d = new Date();
        function pad(value) { return value < 10 ? "0" + value : "" + value; }
        return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " +
               pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
    }

    function addRecentOutput(musicxmlPath, tagsPath, transformName, pieceId) {
        var path = normalizePath(musicxmlPath);
        for (var i = 0; i < recentOutputsModel.count; i++) {
            var item = recentOutputsModel.get(i);
            if (item.musicxmlPath === path) {
                recentOutputsModel.remove(i);
                break;
            }
        }

        recentOutputsModel.insert(0, {
            musicxmlPath: path,
            tagsPath: normalizePath(tagsPath || ""),
            transform: transformName || "UNKNOWN",
            pieceId: pieceId || "",
            timestamp: nowStamp()
        });

        while (recentOutputsModel.count > historyLimit) {
            recentOutputsModel.remove(recentOutputsModel.count - 1);
        }

        persistRecentOutputs();
    }

    function openRecentOutput(pathValue) {
        var url = Qt.resolvedUrl(pathValue);
        var opened = Qt.openUrlExternally(url);
        if (!opened) {
            statusText.text = "Could not open output automatically: " + pathValue;
        }
        return opened;
    }

    function serializeRecentOutputs() {
        var items = [];
        for (var i = 0; i < recentOutputsModel.count; i++) {
            var entry = recentOutputsModel.get(i);
            items.push({
                musicxmlPath: entry.musicxmlPath,
                tagsPath: entry.tagsPath,
                transform: entry.transform,
                pieceId: entry.pieceId,
                timestamp: entry.timestamp
            });
        }
        return JSON.stringify(items);
    }

    function persistRecentOutputs() {
        try {
            pluginSettings.recentOutputsJson = serializeRecentOutputs();
        } catch (e) {
            statusText.text = "Failed to persist output history: " + e;
        }
    }

    function loadRecentOutputs() {
        recentOutputsModel.clear();
        if (!pluginSettings.recentOutputsJson || !pluginSettings.recentOutputsJson.length) {
            return;
        }

        try {
            var data = JSON.parse(pluginSettings.recentOutputsJson);
            if (!Array.isArray(data)) {
                return;
            }

            for (var i = 0; i < data.length && i < historyLimit; i++) {
                var entry = data[i];
                recentOutputsModel.append({
                    musicxmlPath: entry.musicxmlPath || "",
                    tagsPath: entry.tagsPath || "",
                    transform: entry.transform || "UNKNOWN",
                    pieceId: entry.pieceId || "",
                    timestamp: entry.timestamp || ""
                });
            }
        } catch (e) {
            statusText.text = "Could not load persisted output history";
        }
    }

    function clearRecentOutputs() {
        recentOutputsModel.clear();
        persistRecentOutputs();
    }

    function runTransformReconstructOpen() {
        if (pipelineRunning) {
            statusText.text = "Pipeline already running";
            return;
        }

        pipelineProcess.program = pythonField.text;
        pipelineProcess.arguments = [
            normalizePath(projectRootField.text + "/ml/pipeline_runner.py"),
            "--input", reconstructSourceTokensField.text,
            "--transform", transformCombo.currentText,
            "--transformed-tokens", reconstructInputField.text,
            "--output-musicxml", reconstructXmlOutField.text,
            "--output-tags-json", reconstructTagsOutField.text,
            "--registry", "../config/tag_registry.json",
            "--piece-id", reconstructPieceIdField.text
        ];

        executionLog.text = "Running pipeline...\n" + pipelineProcess.program + " " + pipelineProcess.arguments.join(" ");
        statusText.text = "Running transform → reconstruct → integrity check...";
        pipelineRunning = true;
        try {
            pipelineProcess.start();
        } catch (e) {
            pipelineRunning = false;
            statusText.text = "Failed to start pipeline process: " + e;
            executionLog.text = "Start error: " + e;
        }
    }

    Process {
        id: pipelineProcess

        onFinished: function(exitCode, exitStatus) {
            pipelineRunning = false;

            var outText = "";
            var errText = "";
            try {
                outText = pipelineProcess.readAllStandardOutput();
                errText = pipelineProcess.readAllStandardError();
            } catch (e) {
                outText = "";
                errText = "Unable to read process output: " + e;
            }

            executionLog.text = "STDOUT:\n" + outText + "\n\nSTDERR:\n" + errText;

            if (exitCode === 0) {
                var parsed = null;
                try {
                    parsed = JSON.parse(outText);
                } catch (parseErr) {
                    parsed = null;
                }

                if (parsed && parsed.ok) {
                    addRecentOutput(parsed.output_musicxml || reconstructXmlOutField.text,
                                    parsed.output_tags_json || reconstructTagsOutField.text,
                                    parsed.transform || transformCombo.currentText,
                                    reconstructPieceIdField.text);
                } else {
                    addRecentOutput(reconstructXmlOutField.text,
                                    reconstructTagsOutField.text,
                                    transformCombo.currentText,
                                    reconstructPieceIdField.text);
                }

                statusText.text = "Pipeline succeeded. Opening reconstructed MusicXML in MuseScore...";
                var opened = openRecentOutput(reconstructXmlOutField.text);
                if (!opened) {
                    statusText.text = "Pipeline succeeded, but auto-open failed. Open file manually: " + reconstructXmlOutField.text;
                }
            } else {
                statusText.text = "Pipeline failed. See execution log for details.";
            }
        }

        onErrorOccurred: function(error) {
            pipelineRunning = false;
            statusText.text = "Execution error while running pipeline. Check Python path and permissions.";
            executionLog.text = "Process error: " + error;
        }
    }

    function refreshSpanList() {
        var flat = SpanEditor.flattenWithDepth(metadata.spans, 0, []);
        spanListModel.clear();
        for (var i = 0; i < flat.length; i++) {
            spanListModel.append({
                spanId: flat[i].span.id,
                label: Utils.spanLabel(flat[i].span),
                depth: flat[i].depth,
                color: Utils.categoryColor(flat[i].span.category),
                raw: JSON.stringify(flat[i].span)
            });
        }
    }

    function applySpanFormToMetadata(editMode) {
        var spanObj = {
            id: editMode ? selectedSpanId : MetadataManager.generateUUID(),
            category: spanCategoryCombo.currentText,
            name: spanNameField.text,
            start: {
                measure: Number(startMeasureField.text || 1),
                beat: Number(startBeatField.text || 1.0),
                voice: startVoiceField.text.length ? Number(startVoiceField.text) : undefined
            },
            end: {
                measure: Number(endMeasureField.text || 1),
                beat: Number(endBeatField.text || 1.0),
                voice: endVoiceField.text.length ? Number(endVoiceField.text) : undefined
            },
            children: []
        };

        if (editMode) {
            metadata.spans = SpanEditor.updateSpan(metadata.spans, selectedSpanId, spanObj);
        } else {
            metadata.spans = SpanEditor.addSpan(metadata.spans, spanObj, selectedSpanParentId.length ? selectedSpanParentId : null);
        }

        var containmentErrors = SpanEditor.validateContainment(metadata.spans);
        if (containmentErrors.length > 0) {
            statusText.text = "Containment error: " + containmentErrors[0];
        } else {
            statusText.text = editMode ? "Span updated" : "Span added";
        }
        refreshSpanList();
    }

    ListModel { id: spanListModel }
    ListModel { id: recentOutputsModel }
    Settings {
        id: pluginSettings
        category: "music_ai_plugin"
        property string recentOutputsJson: ""
    }

    Component.onCompleted: {
        refreshSpanList();
        loadRecentOutputs();
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8

        TabBar {
            id: tabs
            Layout.fillWidth: true
            TabButton { text: "Metadata" }
            TabButton { text: "Spans" }
            TabButton { text: "Model" }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabs.currentIndex

            Item {
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 8

                    GridLayout {
                        columns: 2
                        columnSpacing: 12
                        rowSpacing: 8

                        Label { text: "Piece ID" }
                        TextField {
                            id: pieceIdField
                            text: metadata.piece_id
                            onEditingFinished: metadata.piece_id = text
                        }

                        Label { text: "Composer" }
                        TextField {
                            text: metadata.global.COMPOSER
                            onEditingFinished: metadata.global.COMPOSER = text
                        }

                        Label { text: "Genre" }
                        TextField {
                            text: metadata.global.GENRE
                            onEditingFinished: metadata.global.GENRE = text
                        }

                        Label { text: "Form" }
                        TextField {
                            text: metadata.global.FORM
                            onEditingFinished: metadata.global.FORM = text
                        }

                        Label { text: "Era" }
                        TextField {
                            text: metadata.global.ERA
                            onEditingFinished: metadata.global.ERA = text
                        }

                        Label { text: "Key" }
                        TextField {
                            text: metadata.global.KEY
                            onEditingFinished: metadata.global.KEY = text
                        }

                        Label { text: "Time Signature" }
                        TextField {
                            text: metadata.global.TIME_SIGNATURE
                            onEditingFinished: metadata.global.TIME_SIGNATURE = text
                        }

                        Label { text: "Instrumentation (CSV)" }
                        TextField {
                            text: Utils.toCsv(metadata.global.INSTRUMENTATION)
                            onEditingFinished: metadata.global.INSTRUMENTATION = Utils.parseCsvList(text)
                        }
                    }

                    RowLayout {
                        spacing: 8
                        Button {
                            text: "Validate JSON"
                            onClicked: {
                                var errors = MetadataManager.validateMetadata(metadata, registry);
                                statusText.text = errors.length ? ("Validation failed: " + errors.join(" | ")) : "Validation passed";
                            }
                        }
                        Button {
                            text: "Preview JSON"
                            onClicked: {
                                jsonPreview.text = MetadataManager.metadataToPrettyJson(metadata);
                            }
                        }
                    }

                    TextArea {
                        id: jsonPreview
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        wrapMode: TextArea.NoWrap
                        text: MetadataManager.metadataToPrettyJson(metadata)
                    }
                }
            }

            Item {
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 8

                    GroupBox {
                        title: "Span Editor"
                        Layout.fillWidth: true
                        ColumnLayout {
                            anchors.fill: parent
                            spacing: 8

                            GridLayout {
                                columns: 4
                                rowSpacing: 8
                                columnSpacing: 8

                                Label { text: "Parent Span ID (optional)" }
                                TextField { id: parentSpanField; Layout.columnSpan: 3; text: selectedSpanParentId }

                                Label { text: "Category" }
                                ComboBox {
                                    id: spanCategoryCombo
                                    model: Object.keys(root.registry.span_categories)
                                }

                                Label { text: "Name" }
                                TextField { id: spanNameField }

                                Label { text: "Start Measure" }
                                TextField { id: startMeasureField; text: "1" }
                                Label { text: "Start Beat" }
                                TextField { id: startBeatField; text: "1.0" }

                                Label { text: "Start Voice" }
                                TextField { id: startVoiceField; placeholderText: "optional" }
                                Label { text: "End Measure" }
                                TextField { id: endMeasureField; text: "1" }

                                Label { text: "End Beat" }
                                TextField { id: endBeatField; text: "1.0" }
                                Label { text: "End Voice" }
                                TextField { id: endVoiceField; placeholderText: "optional" }
                            }

                            RowLayout {
                                spacing: 8
                                Button {
                                    text: "Add Span"
                                    onClicked: {
                                        selectedSpanParentId = parentSpanField.text;
                                        applySpanFormToMetadata(false);
                                    }
                                }
                                Button {
                                    text: "Update Selected"
                                    enabled: selectedSpanId.length > 0
                                    onClicked: {
                                        applySpanFormToMetadata(true);
                                    }
                                }
                                Button {
                                    text: "Delete Selected"
                                    enabled: selectedSpanId.length > 0
                                    onClicked: {
                                        metadata.spans = SpanEditor.deleteSpan(metadata.spans, selectedSpanId);
                                        selectedSpanId = "";
                                        refreshSpanList();
                                    }
                                }
                            }
                        }
                    }

                    GroupBox {
                        title: "Nested Span Visualization"
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        ListView {
                            anchors.fill: parent
                            model: spanListModel
                            clip: true
                            delegate: Rectangle {
                                width: ListView.view.width
                                height: 30
                                color: selectedSpanId === spanId ? "#2c3e50" : "transparent"
                                border.color: color
                                border.width: Utils.borderForDepth(depth)

                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    anchors.left: parent.left
                                    anchors.leftMargin: 8 + (depth * 16)
                                    color: selectedSpanId === spanId ? "white" : "black"
                                    text: label
                                }

                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: {
                                        selectedSpanId = spanId;
                                        var spanObj = JSON.parse(raw);
                                        spanCategoryCombo.currentIndex = spanCategoryCombo.find(spanObj.category);
                                        spanNameField.text = spanObj.name;
                                        startMeasureField.text = spanObj.start.measure;
                                        startBeatField.text = spanObj.start.beat;
                                        startVoiceField.text = spanObj.start.voice === undefined ? "" : spanObj.start.voice;
                                        endMeasureField.text = spanObj.end.measure;
                                        endBeatField.text = spanObj.end.beat;
                                        endVoiceField.text = spanObj.end.voice === undefined ? "" : spanObj.end.voice;
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Item {
                ColumnLayout {
                    anchors.fill: parent
                    spacing: 8

                    GroupBox {
                        title: "Model Pipeline"
                        Layout.fillWidth: true
                        ColumnLayout {
                            anchors.fill: parent

                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "Dataset Folder" }
                                TextField { id: datasetPathField; Layout.fillWidth: true; text: "../dataset" }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "Project Root" }
                                TextField { id: projectRootField; Layout.fillWidth: true; text: ".." }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "Python" }
                                TextField { id: pythonField; Layout.fillWidth: true; text: "python" }
                            }

                            RowLayout {
                                Button {
                                    text: "Rebuild Tokenizer"
                                    onClicked: {
                                        commandPreview.text = ModelPanel.buildTokenizerCommand(
                                                    pythonField.text,
                                                    projectRootField.text,
                                                    datasetPathField.text,
                                                    "../config/tag_registry.json",
                                                    "../ml/vocab.json");
                                    }
                                }
                                Button {
                                    text: "Start Training"
                                    onClicked: {
                                        commandPreview.text = ModelPanel.buildTrainCommand(
                                                    pythonField.text,
                                                    projectRootField.text,
                                                    datasetPathField.text,
                                                    "../ml/config.yaml",
                                                    false);
                                    }
                                }
                                Button {
                                    text: "Fine-tune"
                                    onClicked: {
                                        commandPreview.text = ModelPanel.buildTrainCommand(
                                                    pythonField.text,
                                                    projectRootField.text,
                                                    datasetPathField.text,
                                                    "../ml/config.yaml",
                                                    true);
                                    }
                                }
                            }

                            RowLayout {
                                Label { text: "Transformation" }
                                ComboBox {
                                    id: transformCombo
                                    model: ModelPanel.listTransforms()
                                }
                                Button {
                                    text: "Build Transform Command"
                                    onClicked: {
                                        commandPreview.text = ModelPanel.buildTransformCommand(
                                                    pythonField.text,
                                                    projectRootField.text,
                                                    "../dataset/sample_piece/sample_piece.tokens.txt",
                                                    transformCombo.currentText,
                                                    "../dataset/sample_piece/sample_piece.transformed.tokens.txt");
                                    }
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "Source Tokens" }
                                TextField {
                                    id: reconstructSourceTokensField
                                    Layout.fillWidth: true
                                    text: "../dataset/sample_piece/sample_piece.tokens.txt"
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "Reconstruct Input Tokens" }
                                TextField {
                                    id: reconstructInputField
                                    Layout.fillWidth: true
                                    text: "../dataset/sample_piece/sample_piece.transformed.tokens.txt"
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "Output MusicXML" }
                                TextField {
                                    id: reconstructXmlOutField
                                    Layout.fillWidth: true
                                    text: "../dataset/sample_piece/sample_piece.reconstructed.musicxml"
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "Output Tags JSON" }
                                TextField {
                                    id: reconstructTagsOutField
                                    Layout.fillWidth: true
                                    text: "../dataset/sample_piece/sample_piece.reconstructed.tags.json"
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                Label { text: "Piece ID" }
                                TextField {
                                    id: reconstructPieceIdField
                                    Layout.fillWidth: true
                                    text: "sample_piece_reconstructed"
                                }
                                Button {
                                    text: "Build Reconstruct Command"
                                    onClicked: {
                                        commandPreview.text = ModelPanel.buildReconstructCommand(
                                                    pythonField.text,
                                                    projectRootField.text,
                                                    reconstructInputField.text,
                                                    reconstructXmlOutField.text,
                                                    reconstructTagsOutField.text,
                                                    reconstructPieceIdField.text);
                                    }
                                }
                            }

                            RowLayout {
                                Button {
                                    text: "Build Transform + Reconstruct"
                                    onClicked: {
                                        commandPreview.text = ModelPanel.buildTransformAndReconstructCommand(
                                                    pythonField.text,
                                                    projectRootField.text,
                                                    "../dataset/sample_piece/sample_piece.tokens.txt",
                                                    transformCombo.currentText,
                                                    reconstructInputField.text,
                                                    reconstructXmlOutField.text,
                                                    reconstructTagsOutField.text,
                                                    reconstructPieceIdField.text);
                                    }
                                }
                                Button {
                                    text: pipelineRunning ? "Running..." : "Run + Open in MuseScore"
                                    enabled: !pipelineRunning
                                    onClicked: {
                                        commandPreview.text = ModelPanel.buildPipelineRunnerCommand(
                                                    pythonField.text,
                                                    projectRootField.text,
                                                    reconstructSourceTokensField.text,
                                                    transformCombo.currentText,
                                                    reconstructInputField.text,
                                                    reconstructXmlOutField.text,
                                                    reconstructTagsOutField.text,
                                                    "../config/tag_registry.json",
                                                    reconstructPieceIdField.text);
                                        runTransformReconstructOpen();
                                    }
                                }
                            }

                            Label { text: "Command Preview (run locally)" }
                            TextArea {
                                id: commandPreview
                                Layout.fillWidth: true
                                Layout.preferredHeight: 120
                            }

                            Label { text: "Execution Log" }
                            TextArea {
                                id: executionLog
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                readOnly: true
                                wrapMode: TextArea.Wrap
                                text: "No execution yet"
                            }

                            GroupBox {
                                title: "Recent Outputs"
                                Layout.fillWidth: true
                                Layout.preferredHeight: 170

                                ColumnLayout {
                                    anchors.fill: parent
                                    spacing: 6

                                    RowLayout {
                                        Layout.fillWidth: true
                                        Label {
                                            text: recentOutputsModel.count > 0 ? (recentOutputsModel.count + " saved result(s)") : "No successful outputs yet"
                                        }
                                        Item { Layout.fillWidth: true }
                                        Button {
                                            text: "Clear"
                                            enabled: recentOutputsModel.count > 0
                                            onClicked: clearRecentOutputs()
                                        }
                                    }

                                    ListView {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        clip: true
                                        model: recentOutputsModel
                                        delegate: RowLayout {
                                            width: ListView.view.width
                                            spacing: 8

                                            Label {
                                                Layout.fillWidth: true
                                                text: "[" + timestamp + "] " + transform + " → " + musicxmlPath
                                                elide: Text.ElideRight
                                            }

                                            Button {
                                                text: "Open"
                                                onClicked: {
                                                    openRecentOutput(musicxmlPath);
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        Label {
            id: statusText
            Layout.fillWidth: true
            text: "Ready"
            color: "#34495e"
            elide: Text.ElideRight
        }
    }
}
