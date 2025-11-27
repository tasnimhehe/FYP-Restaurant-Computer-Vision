import cv2
import numpy as np
from ultralytics import YOLO

class DemographicsAnalyzer:
    def __init__(self, gender_path='src/perception/gender.pt', age_path='src/perception/agerange.pt'):
        print(f"Loading Demographics Models:\n  - Gender: {gender_path}\n  - Age: {age_path}...")
        
        # Load both models
        self.gender_model = YOLO(gender_path)
        self.age_model = YOLO(age_path)
        
        # Memory to store ID -> Data
        self.memory = {} 
        self.processed_ids = set()

    def _predict_one(self, model, crop):
        """
        Helper to run inference safely on either Detection OR Classification models.
        Returns the raw class name string (e.g., 'kidMale', '0', 'Male').
        """
        try:
            results = model(crop, verbose=False)
            r = results[0]

            # Case A: Classification Model (returns probabilities)
            if hasattr(r, 'probs') and r.probs is not None:
                top_class_index = r.probs.top1
                return r.names[top_class_index]

            # Case B: Detection Model (returns bounding boxes)
            elif hasattr(r, 'boxes') and r.boxes is not None and len(r.boxes) > 0:
                # Find box with highest confidence inside the crop
                best_box = max(r.boxes, key=lambda x: x.conf[0])
                class_id = int(best_box.cls[0])
                return r.names[class_id]

        except Exception as e:
            # print(f"Inference error: {e}") 
            pass
            
        return None

    def analyze(self, frame, xyxy, tracker_id):
        """
        Returns: {'gender': 'Male/Female', 'age_group': 'Adult/Child/Senior'}
        """
        # 1. Check Memory
        if tracker_id in self.memory:
            return self.memory[tracker_id]

        # 2. Crop the person
        x1, y1, x2, y2 = map(int, xyxy)
        h, w, _ = frame.shape
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w, x2), min(h, y2)
        
        crop = frame[y1:y2, x1:x2]
        
        # Default values
        final_gender = "Unknown"
        final_age = "Unknown"

        if crop.size > 0:
            # --- STEP 3: DETERMINE GENDER (Using gender.pt ONLY) ---
            raw_gender = self._predict_one(self.gender_model, crop)
            if raw_gender:
                g_str = str(raw_gender).lower()
                if g_str in ['0', 'male', 'man', 'm']:
                    final_gender = "Male"
                elif g_str in ['1', 'female', 'woman', 'f']:
                    final_gender = "Female"
                else:
                    # Fallback if label is something else
                    final_gender = str(raw_gender).capitalize()

            # --- STEP 4: DETERMINE AGE (Using agerange.pt) ---
            # We ignore the gender part of these labels
            raw_age_label = self._predict_one(self.age_model, crop)
            
            if raw_age_label:
                # raw_age_label examples: "kidFemale", "adultMale", "7"
                label_str = str(raw_age_label).lower()
                
                # Logic: Check keywords regardless of gender suffix
                if "kid" in label_str:
                    final_age = "Child"
                elif "senior" in label_str:
                    final_age = "Senior"
                elif "adult" in label_str:
                    final_age = "Adult"
                elif "young" in label_str:
                    final_age = "Adult" # Mapping "Young" to Adult
                
                # Fallback for numeric labels (if names aren't loaded)
                # {0: 'adultFemale', 1: 'adultMale', 2: 'kidFemale', 3: 'kidMale', 
                #  4: 'seniorFemale', 5: 'seniorMale', 6: 'youngFemale', 7: 'youngMale'}
                elif label_str.isdigit():
                    idx = int(label_str)
                    if idx in [2, 3]: # kid
                        final_age = "Child"
                    elif idx in [4, 5]: # senior
                        final_age = "Senior"
                    elif idx in [0, 1, 6, 7]: # adult / young
                        final_age = "Adult"

        # 5. Save and Return
        result = {'gender': final_gender, 'age_group': final_age}
        self.memory[tracker_id] = result
        return result

    def get_new_detections(self):
        new_ids = []
        for tid in self.memory:
            if tid not in self.processed_ids:
                new_ids.append({'id': tid, **self.memory[tid]})
                self.processed_ids.add(tid)
        return new_ids