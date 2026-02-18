.pragma library

function deepClone(value) {
    return JSON.parse(JSON.stringify(value));
}

function categoryColor(category) {
    var colors = {
        TECHNIQUE: "#e67e22",
        SECTION: "#3498db",
        HARMONY: "#2ecc71",
        MOTIF: "#9b59b6",
        RHYTHM: "#e74c3c"
    };
    return colors[category] || "#95a5a6";
}

function borderForDepth(depth) {
    return Math.max(1, Math.min(6, (depth || 0) + 1));
}

function spanLabel(span) {
    return span.category + ":" + span.name + " [m" + span.start.measure + "b" + span.start.beat + " → m" + span.end.measure + "b" + span.end.beat + "]";
}

function parseCsvList(value) {
    if (!value) {
        return [];
    }
    var parts = value.split(",");
    var out = [];
    for (var i = 0; i < parts.length; i++) {
        var cleaned = parts[i].trim();
        if (cleaned.length > 0) {
            out.push(cleaned);
        }
    }
    return out;
}

function toCsv(valueList) {
    if (!Array.isArray(valueList)) {
        return "";
    }
    return valueList.join(", ");
}
