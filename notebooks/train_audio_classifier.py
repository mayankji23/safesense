"""
Training script for the SafeSense Audio Distress Classifier.

To run on Kaggle Notebooks or Google Colab with a free GPU:
1. Ensure you have the required libraries installed:
   !pip install kagglehub tensorflow tensorflow-hub librosa pandas scikit-learn
2. Run this script directly.

Datasets: ESC-50, Human Screaming Detection
Model: YAMNet (Feature Extractor) + Custom Dense Head
Classes: scream, gunshot, glass_breaking, explosion, normal
"""

import os
import glob
import librosa
import numpy as np
import tensorflow as tf
import tensorflow_hub as hub
from tensorflow.keras.layers import Dense, Dropout, Input
from tensorflow.keras.models import Model
from tensorflow.keras.callbacks import EarlyStopping, ModelCheckpoint
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
import kagglehub
import pandas as pd
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SR = 16000
DURATION = 3.0 # seconds
BATCH_SIZE = 32
EPOCHS = 30

# Class mapping
CLASSES = ['normal', 'scream', 'gunshot', 'glass_breaking', 'explosion']
CLASS_MAP = {k: v for v, k in enumerate(CLASSES)}

def load_audio(file_path):
    """Load and resample audio to 16kHz mono."""
    try:
        # Load up to DURATION seconds
        wav, _ = librosa.load(file_path, sr=SR, duration=DURATION, mono=True)
        # Pad if shorter
        if len(wav) < SR * DURATION:
            wav = np.pad(wav, (0, int(SR * DURATION) - len(wav)), 'constant')
        return wav
    except Exception as e:
        logger.warning(f"Error loading {file_path}: {e}")
        return None

def build_model():
    """Build the audio classification model using YAMNet."""
    yamnet_model_handle = 'https://tfhub.dev/google/yamnet/1'
    yamnet_model = hub.load(yamnet_model_handle)
    
    # Custom head
    inputs = Input(shape=(1024,), name='yamnet_embedding')
    x = Dense(256, activation='relu')(inputs)
    x = Dropout(0.3)(x)
    outputs = Dense(len(CLASSES), activation='softmax')(x)
    
    head_model = Model(inputs=inputs, outputs=outputs)
    return yamnet_model, head_model

def get_yamnet_embeddings(wav, yamnet_model):
    """Extract embeddings from YAMNet."""
    # YAMNet expects waveform values in [-1.0, 1.0]
    scores, embeddings, spectrogram = yamnet_model(wav)
    # Average the embeddings over frames
    return tf.reduce_mean(embeddings, axis=0).numpy()

def main():
    logger.info("Downloading datasets...")
    esc50_path = kagglehub.dataset_download('mmoreaux/environmental-sound-classification-50')
    scream_path = kagglehub.dataset_download('kneroma/human-screaming-detection')
    
    logger.info("Processing metadata...")
    data = []
    
    # Process ESC-50
    esc50_meta_path = os.path.join(esc50_path, "esc50.csv")
    if os.path.exists(esc50_meta_path):
        esc50_df = pd.read_csv(esc50_meta_path)
        for _, row in esc50_df.iterrows():
            filepath = os.path.join(esc50_path, "audio", "audio", row['filename'])
            if not os.path.exists(filepath):
                 filepath = os.path.join(esc50_path, "audio", row['filename'])
                 
            category = row['category']
            
            # Map ESC-50 categories
            if category == 'glass_breaking':
                label = 'glass_breaking'
            elif category == 'gunshot':
                label = 'gunshot'
            elif category == 'fireworks':
                label = 'explosion'
            else:
                label = 'normal'
                
            data.append({'filepath': filepath, 'label': label})
            
    # Process Human Screaming Dataset
    # Assuming positive class in specific folder or metadata
    scream_audio_dir = os.path.join(scream_path, "Audio")
    if os.path.exists(scream_audio_dir):
        for root, dirs, files in os.walk(scream_audio_dir):
            for file in files:
                if file.endswith('.wav'):
                    filepath = os.path.join(root, file)
                    # Determine label based on folder structure or name
                    # Typical structure: screaming/ vs non-screaming/
                    if 'scream' in root.lower() or 'scream' in file.lower():
                        label = 'scream'
                    else:
                        label = 'normal'
                    data.append({'filepath': filepath, 'label': label})
                    
    df = pd.DataFrame(data)
    logger.info(f"Total samples found: {len(df)}")
    
    df['label_idx'] = df['label'].map(CLASS_MAP)
    
    # Drop valid files check for brevity, assuming datasets are clean
    
    logger.info("Loading YAMNet...")
    yamnet_model, head_model = build_model()
    
    # Pre-compute embeddings for faster training
    logger.info("Extracting embeddings (this may take a while)...")
    X = []
    y = []
    
    for _, row in df.iterrows():
        wav = load_audio(row['filepath'])
        if wav is not None:
            embedding = get_yamnet_embeddings(wav, yamnet_model)
            X.append(embedding)
            y.append(row['label_idx'])
            
    X = np.array(X)
    y = tf.keras.utils.to_categorical(y, num_classes=len(CLASSES))
    
    X_train, X_val, y_train, y_val = train_test_split(X, y, test_size=0.2, random_state=42)
    
    logger.info("Training classification head...")
    head_model.compile(optimizer=tf.keras.optimizers.Adam(learning_rate=1e-3),
                       loss='categorical_crossentropy',
                       metrics=['accuracy'])
                       
    callbacks = [
        EarlyStopping(patience=5, restore_best_weights=True),
    ]
    
    head_model.fit(X_train, y_train,
                   validation_data=(X_val, y_val),
                   epochs=EPOCHS,
                   batch_size=BATCH_SIZE,
                   callbacks=callbacks)
                   
    logger.info("Saving model...")
    # Save the FULL model (architecture + weights), not weights-only:
    # backend/app/ml/yamnet_audio_detector.py loads it with
    # tf.keras.models.load_model() (with a weights-only fallback).
    head_model.save('yamnet_distress_head.h5')
    
    logger.info("Evaluating...")
    y_pred = head_model.predict(X_val)
    y_pred_classes = np.argmax(y_pred, axis=1)
    y_true_classes = np.argmax(y_val, axis=1)
    
    print("Classification Report:")
    print(classification_report(y_true_classes, y_pred_classes, target_names=CLASSES))
    
    print("Confusion Matrix:")
    print(confusion_matrix(y_true_classes, y_pred_classes))
    
    logger.info("Training complete.")

if __name__ == "__main__":
    main()
