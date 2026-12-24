# Third-party temporal fall model: source and distribution note

- Upstream: [bakhtiyorjondadajonov/fall-detection-vison](https://github.com/bakhtiyorjondadajonov/fall-detection-vison)
- Source revision used by the adapter: `1e2bf261b93ee242623f119e82fd31b3527bdcb0` (pinned; no upstream Python package is imported).
- The upstream README says the project is for educational and research purposes. The repository does not provide a separate license file granting general commercial redistribution. Its exported ONNX weights, training code, and referenced data may have separate terms. **This PineSight package does not redistribute those weights.** Obtain and use them only after reviewing upstream and underlying model/data terms. This integration is not legal advice.
- Model exports expected: `yolo11n-pose.onnx`, `fall_detector.onnx`, and `fall_detector.onnx.data`, under an `exports` folder. The adapter checks exact SHA-256 hashes for the pinned files before loading.
- Default source checkout path: `../work/fall-detection-vison/models/exports` relative to PineSight. For other locations, set `PINE_FALL_MODELS` to the exports folder (not the parent `models` folder).
- CareMotion 0.8.0 installs only the two verified fall_detector files on the user’s CAM, reusing native NPU pose and classifying on the CAM CPU. The PC fallback needs all three files. Both channels are experimental. It is not a medical or emergency system. Synthetic CAM checks do not validate real-world accuracy. Other model and dataset license obligations remain with the user.

Example after obtaining an authorized model export:

```powershell
$env:PINE_FALL_MODELS='F:\models\fall-detection-vison\models\exports'
.\start.cmd
```
