# **SignIt — Bidirectional Indian Sign Language Recognition and Learning**

SignIt is an interactive Indian Sign Language (ISL) learning and research application developed as part of a bidirectional ISL communication project. It bridges two complementary tasks: recognizing a sign performed in front of a camera, and presenting a selected sign to a learner through visual demonstrations.

The application combines Google MediaPipe landmark tracking, a trained bidirectional long short-term memory (BiLSTM) model exported to ONNX, browser-side inference, a structured vocabulary curriculum, and synchronized collection of video and landmark sequences for future model improvement.

The repository contains the **web application, exported recognition model and sign visualization assets**. Its reverse direction currently presents isolated vocabulary items from stored sign animations and guide videos; unrestricted sentence-to-ISL translation, the broader gloss-generation research pipeline, and Python model training are not included in this checkout.

## Table of contents

- [Core features](#core-features)
- [System architecture](#system-architecture)
- [Sign recognition pipeline](#sign-recognition-pipeline)
- [Sign visualization](#sign-visualization)
- [Learning and arcade modes](#learning-and-arcade-modes)
- [Dataset collection and export](#dataset-collection-and-export)
- [Technology stack and packages](#technology-stack-and-packages)
- [Project layout](#project-layout)
- [Installation and execution](#installation-and-execution)
- [Validation and limitations](#validation-and-limitations)
- [Dataset attribution and privacy](#dataset-attribution-and-privacy)

## Core features

- Recognizes **91 ISL vocabulary classes** using a temporal BiLSTM classifier executed locally through ONNX Runtime Web.
- Tracks both hands and facial landmarks with MediaPipe, enabling posture and movement information rather than relying on raw image classification.
- Displays sign demonstrations with animated landmark-based hand skeletons and available ISL guide videos.
- Provides ten curriculum chapters, searchable vocabulary, guided practice and a sign-recognition arcade.
- Records real camera takes with synchronized landmarks, optional video, target labels and predicted labels.
- Supports dataset inspection and export as a structured ZIP archive for research and retraining.
- Stores practice progress and recorded samples locally in the browser.
- Provides a separate simulated demo mode for exercising the interface without a real signing session.

## System architecture

```text
       Sign recognition: ISL -> label
       --------------------------------
          Webcam video frames
                  |
                  v
      MediaPipe hand / face tracking
       world + screen coordinates
                  |
                  v
       TypeScript preprocessing
       trim, scale, resample to 32
                  |
                  v
       ONNX Runtime Web / BiLSTM
          [1, 32, 133] -> logits
                  |
                  v
       Softmax / ranked predictions
                  |
                  v
       Practice and arcade feedback


       Sign presentation: label -> ISL
       --------------------------------
          Selected vocabulary item
                  |
         +--------+--------+
         |                 |
         v                 v
     Guide video     Landmark animation JSON
         |                 |
         +--------+--------+
                  v
          Visual demonstration


       Research dataset collection
       --------------------------------
       Camera video + landmark frames
                  |
                  v
           IndexedDB samples
                  |
                  v
         Exported research ZIP
```

Recognition and visualization share a common vocabulary. A label is used to look up learning metadata, reference clips and animations, making it possible both to interpret a learner's input and to demonstrate the target sign.

## Sign recognition pipeline

### 1. Webcam and landmark extraction

`src/services/vision.ts` manages initialization, camera lifecycle and frame processing using the MediaPipe Tasks Vision API. The Hand Landmarker tracks up to two hands and reports 21 landmarks per hand. World-space coordinates capture hand shape and the normalized screen coordinates preserve image-relative position. The Face Landmarker provides up to 478 facial landmark coordinates where available.

Live frames use consistent handedness slots (right then left); missing hands occupy zero-filled slots. MediaPipe attempts GPU execution first, with CPU and remote-resource fallbacks for initialization failures.

The application draws the detected hand skeleton over the camera feed to give the learner immediate visual feedback.

### 2. Temporal feature preprocessing

A sign can be defined by motion as well as pose, so a frame alone may be ambiguous. `src/services/preprocess.ts` transforms a variable-length recording into the model's fixed-length sequence.

The shipped configuration (`public/model/config.json`) specifies:

| Parameter | Value |
| --- | --- |
| Recognition classes | 91 |
| Sequence length | 32 frames |
| Features per frame | 133 |
| World-coordinate scale | 10.0 |
| Relative-position scale | 0.25 |
| Palm landmarks | 0, 5, 9, 13, 17 |
| Model input | `features`: float32, `[batch, 32, 133]` |
| Model output | `logits`: float32, `[batch, 91]` |

The feature vector is constructed as:

```text
Right hand: 21 × 3 coordinates + 1 presence indicator = 64
Left hand:  21 × 3 coordinates + 1 presence indicator = 64
Position:   2 values per hand relative to face + 1 face flag = 5
Total:      64 + 64 + 5 = 133
```

The palm's screen-relative position is computed relative to the face bounding-box scale. Where a face is temporarily missing, the nearest available face frame is used; if no usable face exists, the position vector stays zero-filled. Leading and trailing no-hand frames are removed, and the remaining sequence is resampled to 32 frames.

This approach reduces the amount of data the classifier must process, preserves useful motion, and makes feature preparation consistent with the exported model.

### 3. BiLSTM inference

`src/services/islRecognizer.ts` loads the configuration and `public/model/model.onnx` using ONNX Runtime Web. A recording goes through the recognizer states:

```text
unloaded -> loading -> ready -> countdown -> recording
                                     ^            |
                                     |            v
                                     +------ classifying
```

There are two seconds of countdown followed by a 2.5-second recording window. The recognizer validates that hand data was captured and sends a float32 tensor of shape `[1, 32, 133]` to the model.

A BiLSTM processes a sequence in both temporal directions, allowing ordered hand configurations and movement trajectories throughout the recorded take to influence the class prediction. Unlike a static pose classifier, it can distinguish signs that may look similar in individual frames. Because inference uses a recorded window, it is not continuous streaming sentence recognition.

ONNX allows the exported model to execute in the browser without running a Python inference API on a server.

### 4. Prediction and learner feedback

The model emits unnormalized logits. A numerically stable softmax transforms those values into class probabilities:

```text
p(i) = exp(logit(i) - max(logits)) / sum_j exp(logit(j) - max(logits))
```

The top five classes are ranked by confidence. In real practice mode, success requires the target label to be the top prediction with confidence of at least **0.45**. Wrong signs or low-confidence attempts produce visual and audio feedback. These confidence values are model scores, not independently calibrated probabilities of a correct real-world translation.

Demo mode can simulate a successful attempt and is not an accuracy evaluation.

## Sign visualization

`src/components/SignVisualizer.tsx` resolves selected sign IDs against `public/animations/` and `public/guides/`. The animation files store successive hand landmarks with presence information. The visualizer normalizes hand size, projects the 3D coordinates to a 2D Canvas display, draws the skeletal connections and plays the sequence using `requestAnimationFrame`.

Guide clips, where provided, give a real-person reference. Learners can compare their attempt against the video and landmark animation before switching to camera practice. The current browser implementation is a Canvas-based isolated-sign renderer; it does not perform arbitrary text-to-gloss generation or full 3D avatar sentence synthesis.

## Learning and arcade modes

| Mode | Purpose |
| --- | --- |
| Learning path | Ten chapters covering greetings, pronouns, family, people, time, days, animals, colours and objects/concepts |
| Guided learning | English/Hindi labels, sign instructions, guide video, animation and camera practice |
| SignBurst arcade | Recognize target signs to pop matching bubbles, complete rounds and build score/combo progress |
| Dictionary | Browse and search vocabulary and start practice for a selected sign |
| Dataset hub | Review/delete recorded samples and export structured research data |

The root React component manages active views (not a server-side routing API). Progress, XP, gems, completed signs and daily streaks are stored using localStorage. The sidebar includes demonstration values when the main Demo Mode setting is enabled.

The arcade and practice components share the vision and recognizer services, ensuring that model inference and feedback are separated from game presentation.

## Dataset collection and export

### Recording

`dataRecorder.ts` uses the browser's MediaRecorder API to collect WebM video where supported and buffers frame-level landmarks at the same time. A take includes its target sign, contributor identifier, recording date, duration, frame count, predicted label, confidence, correctness flag and practice mode.

Samples are stored in IndexedDB (`SignIt_ISL_Dataset_DB`, object store `recorded_samples`) instead of a central backend. A locally generated contributor ID is persisted in localStorage.

### Export layout

The Dataset hub creates a ZIP archive with JSZip:

```text
SignIt dataset export/
├── manifest.json                    # Dataset and sample metadata
├── dataset_manifest.csv             # Tabular index
├── README.md                        # Training-format guidance
└── takes/
    └── <sign_id>/
        └── <take_id>/
            ├── meta.json            # Target, prediction, contributor and quality
            ├── video.webm           # If video capture succeeded
            └── landmarks/
                ├── hands.json           # [N][2][21][3], world coordinates
                ├── hands_screen.json    # [N][2][21][3], screen coords
                └── face_coords.json     # Per-frame face array or null
```

Older or alternate samples lacking raw model frames may contain `landmarkSequence.json` instead of the three separate landmark files.

To inspect an exported take using Python's standard library:

```python
from pathlib import Path
import json

for p in Path("takes").glob("*/*/landmarks/hands.json"):
    frames = json.loads(p.read_text())
    print(p.parent.parent.name, "frames:", len(frames))
```

A predicted match is not a human-verified ground-truth annotation. Review samples, filter missing/corrupted frames, and split datasets by contributor or recording session to reduce leakage before retraining. The training scripts referenced by the exported dataset guide belong to the wider research pipeline, not this web checkout.

## Technology stack and packages

| Package or technology | Purpose |
| --- | --- |
| React / React DOM ^19.3.1 | Component-driven UI and state |
| TypeScript ~7.0.2 | Typed landmark, dataset, model and UI interfaces |
| Vite ^8.3.6, `@vitejs/plugin-react` ^6.3.0 | Dev server and production bundling |
| Tailwind CSS ^4.3.5, `@tailwindcss/vite` ^4.3.5 | Layout and styling |
| `@mediapipe/tasks-vision` ^1.2.2 | Hand and face landmark detection |
| `onnxruntime-web` ^1.20.1 | Browser-side ONNX model inference |
| `jszip` ^3.10.2 | Dataset packaging and ZIP export |
| `lucide-react` ^1.70.0 | Interface icons |
| `canvas-confetti` ^1.9.4 | Learning/game success effects |
| `@types/react`, `@types/react-dom`, `@types/canvas-confetti`, `@types/jszip` | TypeScript declarations |
| HTML Canvas, Web Audio, Speech Synthesis | Landmark playback, feedback sounds, English/Hindi label speech |
| MediaRecorder, IndexedDB, localStorage | Recording, local research samples and progress |
| BiLSTM / ONNX | Pretrained temporal recognition model distributed as an inference asset |

Versions are taken from the repository's package manifest; the lockfile records resolved versions.

## Project layout

```text
ISLModel/
├── public/
│   ├── animations/                 # Sign-specific landmark motion JSON
│   ├── guides/                     # Guide MP4 clips and CREDITS.txt
│   ├── model/
│   │   ├── config.json             # Labels and feature configuration
│   │   └── model.onnx              # Exported BiLSTM classifier
│   ├── wasm/                       # MediaPipe WebAssembly runtime
│   ├── hand_landmarker.task
│   └── face_landmarker.task
├── src/
│   ├── components/
│   │   ├── CameraFeed.tsx           # Webcam, timer and recognition feedback
│   │   ├── SignVisualizer.tsx       # Landmark playback and guide clips
│   │   ├── HandDiagram.tsx
│   │   ├── LearnMode.tsx            # Guided practice
│   │   ├── CurriculumPath.tsx       # Chapter progression
│   │   ├── PopSignArcade.tsx        # SignBurst game
│   │   ├── SignDictionary.tsx       # Vocabulary browser
│   │   ├── DataCollectorModal.tsx   # Dataset manager
│   │   ├── MissFeedback.tsx
│   │   ├── Navbar.tsx
│   │   ├── LeftSidebar.tsx
│   │   └── RightSidebar.tsx
│   ├── data/
│   │   └── islCurriculum.ts         # Sign metadata and ten chapters
│   ├── services/
│   │   ├── vision.ts                # MediaPipe and camera service
│   │   ├── preprocess.ts           # Feature extraction / softmax
│   │   ├── islRecognizer.ts        # ONNX recognition state machine
│   │   ├── gestureRecognizer.ts    # Earlier heuristic recognizer
│   │   ├── dataRecorder.ts          # IndexedDB, recordings and ZIP
│   │   ├── audio.ts
│   │   └── speech.ts
│   ├── types/
│   │   ├── dataset.ts
│   │   └── isl.ts
│   ├── assets/
│   ├── App.tsx
│   ├── main.tsx
│   └── index.css
├── index.html
├── package.json
├── package-lock.json
├── tsconfig.json
├── vite.config.ts
└── readme.md
```

## Installation and execution

### Requirements

- Node.js and npm in a version compatible with the repository's Vite release (use a current supported Node.js LTS).
- A recent browser with Canvas, WebAssembly, WebGL/MediaPipe support, IndexedDB and MediaRecorder.
- A working webcam and camera permission for real recognition.
- Network access for CDN-based ONNX Runtime Web WASM and any MediaPipe fallback assets.

### 1. Clone and install

```bash
git clone https://github.com/Reyxpixel/ISLModel.git
cd ISLModel
npm ci
```

If working without the lockfile, use `npm install`. No Python environment or external inference API key is required for the browser application.

### 2. Launch locally

```bash
npm run dev
```

Open <http://localhost:5173>. The dev script binds Vite to the host and starts on port 5173.

1. Choose a vocabulary item from the learning path or dictionary.
2. Study its demonstration, then enter camera practice.
3. Turn off Demo Mode for real evaluation and grant camera access.
4. Start a take using the practice control (or spacebar when the recognizer is ready).
5. Complete the sign during the recording window and inspect the prediction.
6. Open Dataset to review or export captured takes.

### 3. Production build

```bash
npm run build
npm run preview
```

The build runs TypeScript compilation followed by Vite bundling into `dist/`. Preview the built output locally, or deploy that directory to a static host. Serve from HTTPS (or localhost) for webcam access, and preserve the root-relative model, guide and animation asset paths.

### Troubleshooting

| Issue | What to check |
| --- | --- |
| Camera cannot start | Browser permission, HTTPS/localhost, another process or tab using the camera |
| Model does not load | Network access, CDN availability, `public/model/` and ONNX WASM resources |
| Landmark tracking is slow | Hardware acceleration, adequate lighting, camera resolution and device capability |
| Incorrect prediction | Keep both hands visible, perform the entire sign during the 2.5-second window and confirm Demo Mode is off |
| Dataset video missing | MediaRecorder support and storage availability; the application can still record landmarks |
| Build fails during install | Match Node.js to the locked Vite/compiler dependencies and use the repository's lockfile |

## Validation and limitations

The shipped bundle includes 91 class labels; class count is not a measure of test accuracy. Evaluate performance separately from demo mode using held-out real recordings, explicit target labels, confusion pairs, per-class recall and preferably signer-disjoint splits.

- The recognizer classifies one isolated take, not a continuous multi-sign conversation.
- Vocabulary coverage is limited to the exported model's labels.
- Landmark occlusions, view angle, camera lighting, variations in signing speed and unfamiliar signers may affect inference.
- The 2D landmark presentation does not represent all body posture, non-manual grammar or regional variations of ISL.
- The full research-side textual gloss generation, model training and continuous translation pipeline must be integrated separately.
- Browser-local storage is not shared across devices, and clearing site data removes recordings and progress.

Useful next steps include signer-independent evaluation, improved segmentation of consecutive signs, calibration of recognition confidence, richer sign animation and reviewed data collection with ISL experts.

## Dataset attribution and privacy

Guide clips are derived from **INCLUDE: A Large Scale Dataset for Indian Sign Language Recognition** (Sridhar et al., ACM Multimedia 2020, AI4Bharat), distributed under CC BY 4.0. The detailed source recording list, transformations and attribution are provided in [public/guides/CREDITS.txt](public/guides/CREDITS.txt). Dataset record: <https://zenodo.org/records/4010759>.

Video and landmarks can reveal biometric or personal information. Collect only with informed consent, inspect exported data before sharing, and do not assume that a locally stored sample is anonymous. The project is a learning and research prototype, not a replacement for a qualified ISL interpreter.
