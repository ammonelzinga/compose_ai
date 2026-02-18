.pragma library

function defaultMetadata(pieceId) {
    return {
        schema_version: "1.0",
        piece_id: pieceId || "",
        global: {
            COMPOSER: "",
            GENRE: "",
            FORM: "",
            ERA: "",
            KEY: "",
            TIME_SIGNATURE: "",
            INSTRUMENTATION: []
        },
        spans: []
    };
}

function generateUUID() {
    var now = new Date().getTime();
    return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function(c) {
        var r = (now + Math.random() * 16) % 16 | 0;
        now = Math.floor(now / 16);
        return (c === "x" ? r : ((r & 0x3) | 0x8)).toString(16);
    });
}

function deepClone(value) {
    return JSON.parse(JSON.stringify(value));
}

function normalizeSpan(span) {
    var copy = deepClone(span || {});
    copy.id = copy.id || generateUUID();
    copy.category = copy.category || "TECHNIQUE";
    copy.name = copy.name || "";
    copy.start = copy.start || { measure: 1, beat: 1.0 };
    copy.end = copy.end || { measure: copy.start.measure, beat: copy.start.beat };
    copy.children = Array.isArray(copy.children) ? copy.children : [];
    return copy;
}

function positionToScalar(pos) {
    var measure = Number(pos.measure || 0);
    var beat = Number(pos.beat || 0);
    var voice = pos.voice === undefined || pos.voice === null ? -1 : Number(pos.voice);
    return measure * 10000 + beat * 10 + Math.max(voice, -1);
}

function containsPosition(parentStart, parentEnd, childStart, childEnd) {
    return positionToScalar(parentStart) <= positionToScalar(childStart) &&
           positionToScalar(parentEnd) >= positionToScalar(childEnd);
}

function flattenSpans(spans, out) {
    out = out || [];
    for (var i = 0; i < spans.length; i++) {
        out.push(spans[i]);
        flattenSpans(spans[i].children || [], out);
    }
    return out;
}

function validateMetadata(metadata, registry) {
    var errors = [];
    if (!metadata || typeof metadata !== "object") {
        return ["Metadata must be an object"];
    }

    if (metadata.schema_version !== "1.0") {
        errors.push("schema_version must be 1.0");
    }

    if (!metadata.piece_id || typeof metadata.piece_id !== "string") {
        errors.push("piece_id must be a non-empty string");
    }

    var requiredGlobal = ["COMPOSER", "GENRE", "FORM", "ERA", "KEY", "TIME_SIGNATURE", "INSTRUMENTATION"];
    if (!metadata.global) {
        errors.push("global object is required");
    } else {
        for (var g = 0; g < requiredGlobal.length; g++) {
            if (!(requiredGlobal[g] in metadata.global)) {
                errors.push("global." + requiredGlobal[g] + " is required");
            }
        }
        if (!Array.isArray(metadata.global.INSTRUMENTATION)) {
            errors.push("global.INSTRUMENTATION must be an array");
        }
    }

    var seenIds = {};
    var allowedCategories = ["TECHNIQUE", "SECTION", "HARMONY", "MOTIF", "RHYTHM"];
    if (registry && registry.span_categories) {
        allowedCategories = Object.keys(registry.span_categories);
    }

    function validateSpan(span, parent) {
        if (!span.id || typeof span.id !== "string") {
            errors.push("Every span must have a UUID string id");
        } else if (seenIds[span.id]) {
            errors.push("Duplicate span id: " + span.id);
        } else {
            seenIds[span.id] = true;
        }

        if (allowedCategories.indexOf(span.category) < 0) {
            errors.push("Invalid span category: " + span.category);
        }

        if (!span.start || !span.end) {
            errors.push("Span " + span.id + " must have start and end");
        } else {
            var startScalar = positionToScalar(span.start);
            var endScalar = positionToScalar(span.end);
            if (startScalar > endScalar) {
                errors.push("Span " + span.id + " start must be <= end");
            }
            if (parent && !containsPosition(parent.start, parent.end, span.start, span.end)) {
                errors.push("Child span " + span.id + " must be contained in parent " + parent.id);
            }
        }

        if (!Array.isArray(span.children)) {
            errors.push("Span " + span.id + " children must be an array");
        } else {
            for (var i = 0; i < span.children.length; i++) {
                validateSpan(span.children[i], span);
            }
        }
    }

    if (!Array.isArray(metadata.spans)) {
        errors.push("spans must be an array");
    } else {
        for (var i = 0; i < metadata.spans.length; i++) {
            validateSpan(metadata.spans[i], null);
        }
    }

    return errors;
}

function metadataToPrettyJson(metadata) {
    return JSON.stringify(metadata, null, 2);
}
