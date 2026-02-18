.pragma library

var supportedTransforms = [
    "MAJOR_TO_MINOR",
    "MINOR_TO_MAJOR",
    "FUGUEIFY",
    "INVERSION",
    "RETROGRADE",
    "STYLE_TRANSFER:BACH",
    "GENREIFY:BAROQUE"
];

function listTransforms() {
    return supportedTransforms.slice(0);
}

function buildTrainCommand(pythonExecutable, projectRoot, datasetDir, configPath, fineTune) {
    var cmd = [pythonExecutable || "python", projectRoot + "/ml/train.py", "--dataset-dir", datasetDir, "--config", configPath];
    if (fineTune) {
        cmd.push("--fine-tune");
    }
    return cmd.join(" ");
}

function buildTokenizerCommand(pythonExecutable, projectRoot, datasetDir, registryPath, outputPath) {
    var cmd = [
        pythonExecutable || "python",
        projectRoot + "/ml/tokenizer.py",
        "build-vocab",
        "--dataset-dir", datasetDir,
        "--registry", registryPath,
        "--output", outputPath
    ];
    return cmd.join(" ");
}

function buildTransformCommand(pythonExecutable, projectRoot, inputTokens, transformName, outputTokens) {
    var cmd = [
        pythonExecutable || "python",
        projectRoot + "/ml/preprocess.py",
        "transform",
        "--input", inputTokens,
        "--transform", transformName,
        "--output", outputTokens
    ];
    return cmd.join(" ");
}

function buildReconstructCommand(pythonExecutable, projectRoot, inputTokens, outputMusicXml, outputTagsJson, pieceId) {
    var cmd = [
        pythonExecutable || "python",
        projectRoot + "/ml/reconstructor.py",
        "--input", inputTokens,
        "--output-musicxml", outputMusicXml
    ];

    if (outputTagsJson && outputTagsJson.length) {
        cmd.push("--output-tags-json");
        cmd.push(outputTagsJson);
    }

    if (pieceId && pieceId.length) {
        cmd.push("--piece-id");
        cmd.push(pieceId);
    }

    return cmd.join(" ");
}

function buildTransformAndReconstructCommand(pythonExecutable, projectRoot, inputTokens, transformName, transformedTokens, outputMusicXml, outputTagsJson, pieceId) {
    var transformCmd = buildTransformCommand(
                pythonExecutable,
                projectRoot,
                inputTokens,
                transformName,
                transformedTokens);
    var reconstructCmd = buildReconstructCommand(
                pythonExecutable,
                projectRoot,
                transformedTokens,
                outputMusicXml,
                outputTagsJson,
                pieceId);
    return transformCmd + " && " + reconstructCmd;
}

function buildPipelineRunnerCommand(pythonExecutable, projectRoot, inputTokens, transformName, transformedTokens, outputMusicXml, outputTagsJson, registryPath, pieceId) {
    var cmd = [
        pythonExecutable || "python",
        projectRoot + "/ml/pipeline_runner.py",
        "--input", inputTokens,
        "--transform", transformName,
        "--transformed-tokens", transformedTokens,
        "--output-musicxml", outputMusicXml,
        "--output-tags-json", outputTagsJson,
        "--registry", registryPath
    ];

    if (pieceId && pieceId.length) {
        cmd.push("--piece-id");
        cmd.push(pieceId);
    }

    return cmd.join(" ");
}
