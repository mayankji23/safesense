# SafeSense Datasets and Models Information

This document outlines the datasets and pre-trained models used for the SafeSense violence and audio distress detection models.

## Datasets

### 1. Real Life Violence Situations Dataset
- **Kaggle URL**: [mohamedmustafa/real-life-violence-situations-dataset](https://www.kaggle.com/datasets/mohamedmustafa/real-life-violence-situations-dataset)
- **Size**: ~3.5 GB
- **Description**: Contains 1000 violence and 1000 non-violence videos from various sources (CCTV, street cameras, etc.). Used for training the visual violence detection model.
- **Citation**: Mustafa, M. (2020). Real Life Violence Situations Dataset. Kaggle.

### 2. ESC-50: Dataset for Environmental Sound Classification
- **Kaggle URL**: [mmoreaux/environmental-sound-classification-50](https://www.kaggle.com/datasets/mmoreaux/environmental-sound-classification-50)
- **Size**: ~600 MB
- **Description**: Collection of 2000 environmental audio recordings (50 semantic classes, 40 examples per class). Used for 'glass_breaking', 'gunshot', and 'fireworks' (explosion) classes.
- **Citation**: Piczak, K. J. (2015). ESC: Dataset for Environmental Sound Classification. In Proceedings of the 23rd ACM international conference on Multimedia (pp. 1015-1018).

### 3. Human Screaming Detection Dataset
- **Kaggle URL**: [kneroma/human-screaming-detection](https://www.kaggle.com/datasets/kneroma/human-screaming-detection)
- **Size**: ~300 MB
- **Description**: Audio samples containing human screams and non-scream noise. Used to train the 'scream' class in the audio classifier.
- **Citation**: Kneroma. (2021). Human Screaming Detection. Kaggle.

## Download Instructions

### Using Kagglehub (Python)

The easiest way to download the datasets is directly within your Python scripts using `kagglehub`:

```python
import kagglehub

# Download Violence Dataset
violence_path = kagglehub.dataset_download('mohamedmustafa/real-life-violence-situations-dataset')

# Download Audio Datasets
esc50_path = kagglehub.dataset_download('mmoreaux/environmental-sound-classification-50')
scream_path = kagglehub.dataset_download('kneroma/human-screaming-detection')
```

### Using Kaggle CLI (Command Line)

Alternatively, you can use the Kaggle CLI:

```bash
# 1. Ensure Kaggle CLI is installed and API token is configured
pip install kaggle

# 2. Download datasets
kaggle datasets download -d mohamedmustafa/real-life-violence-situations-dataset --unzip
kaggle datasets download -d mmoreaux/environmental-sound-classification-50 --unzip
kaggle datasets download -d kneroma/human-screaming-detection --unzip
```

## Directory Structure After Download

If downloaded manually and placed in a `data/` folder, the structure should look like this:

```
data/
├── real-life-violence/
│   ├── Violence/          # Contains .mp4/.avi videos
│   └── NonViolence/       # Contains .mp4/.avi videos
├── esc50/
│   ├── audio/             # Contains 2000 .wav files
│   └── esc50.csv          # Metadata mapping files to classes
└── human-screaming/
    ├── Audio/             # Positive/Negative samples
    └── ...
```

## Pre-trained Models

### YOLOv8 (Ultralytics)
- **Source**: [Ultralytics YOLOv8](https://github.com/ultralytics/ultralytics)
- **Usage**: Used for object detection (person count, bounding boxes) to extract structural features from video frames.
- **Initialization**: `model = YOLO("yolov8n.pt")` (Downloads automatically on first run)

### YAMNet (TensorFlow Hub)
- **Source**: [TF Hub YAMNet](https://tfhub.dev/google/yamnet/1)
- **Usage**: A deep net that predicts 521 audio event classes from the AudioSet-YouTube corpus. We use it as a feature extractor (1024-dimensional embeddings) to train a custom distress classification head.
- **Initialization**: `model = hub.load('https://tfhub.dev/google/yamnet/1')`

### MobileNetV2 (Keras Applications)
- **Source**: `tensorflow.keras.applications`
- **Usage**: Lightweight CNN used as the backbone for extracting spatial features from video frames. Pre-trained on ImageNet.
- **Initialization**: `MobileNetV2(weights='imagenet', include_top=False)`
