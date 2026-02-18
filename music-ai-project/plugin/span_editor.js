.pragma library

function deepClone(value) {
    return JSON.parse(JSON.stringify(value));
}

function positionToScalar(pos) {
    var measure = Number(pos.measure || 0);
    var beat = Number(pos.beat || 0);
    var voice = pos.voice === undefined || pos.voice === null ? -1 : Number(pos.voice);
    return measure * 10000 + beat * 10 + Math.max(voice, -1);
}

function contains(parent, child) {
    return positionToScalar(parent.start) <= positionToScalar(child.start) &&
           positionToScalar(parent.end) >= positionToScalar(child.end);
}

function flattenWithDepth(spans, depth, out) {
    out = out || [];
    depth = depth || 0;
    for (var i = 0; i < spans.length; i++) {
        var span = spans[i];
        out.push({ span: span, depth: depth });
        flattenWithDepth(span.children || [], depth + 1, out);
    }
    return out;
}

function addSpan(spans, newSpan, parentId) {
    var updated = deepClone(spans || []);
    if (!parentId) {
        updated.push(newSpan);
        return updated;
    }

    function insertInto(nodes) {
        for (var i = 0; i < nodes.length; i++) {
            if (nodes[i].id === parentId) {
                nodes[i].children = nodes[i].children || [];
                nodes[i].children.push(newSpan);
                return true;
            }
            if (insertInto(nodes[i].children || [])) {
                return true;
            }
        }
        return false;
    }

    insertInto(updated);
    return updated;
}

function updateSpan(spans, spanId, patch) {
    var updated = deepClone(spans || []);

    function patchNode(nodes) {
        for (var i = 0; i < nodes.length; i++) {
            if (nodes[i].id === spanId) {
                for (var key in patch) {
                    nodes[i][key] = patch[key];
                }
                return true;
            }
            if (patchNode(nodes[i].children || [])) {
                return true;
            }
        }
        return false;
    }

    patchNode(updated);
    return updated;
}

function deleteSpan(spans, spanId) {
    var updated = deepClone(spans || []);

    function remove(nodes) {
        for (var i = nodes.length - 1; i >= 0; i--) {
            if (nodes[i].id === spanId) {
                nodes.splice(i, 1);
                return true;
            }
            if (remove(nodes[i].children || [])) {
                return true;
            }
        }
        return false;
    }

    remove(updated);
    return updated;
}

function validateContainment(spans) {
    var errors = [];

    function walk(nodes, parent) {
        for (var i = 0; i < nodes.length; i++) {
            var node = nodes[i];
            if (parent && !contains(parent, node)) {
                errors.push("Span " + node.id + " is not contained in parent " + parent.id);
            }
            walk(node.children || [], node);
        }
    }

    walk(spans || [], null);
    return errors;
}
