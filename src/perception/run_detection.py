import cv2
from ultralytics import YOLO
import sys

# --- CONFIGURATION ---

# 1. Path to YOUR custom-trained model weights.
# This should be the 'best.pt' file you downloaded from Google Colab.
MODEL_PATH = 'src/perception/best.pt'

# 2. Path to the video you want to test the model on.
# Change this to the name of one of the video files in your 'dev_dataset' folder.
VIDEO_PATH = 'dev_dataset/Surya-Restaurant-cctv.mp4' 

# --- SCRIPT START ---

try:
    # Load the custom-trained YOLOv8 model from the specified path.
    model = YOLO(MODEL_PATH)
    print("Model loaded successfully.")
except Exception as e:
    print(f"Error loading model: {e}")
    sys.exit() # Exit the script if the model can't be loaded.

# Use OpenCV to open the video file.
cap = cv2.VideoCapture(VIDEO_PATH)
if not cap.isOpened():
    print(f"Error: Could not open video file at {VIDEO_PATH}")
    sys.exit() # Exit the script if the video can't be opened.

print("Starting video processing... Press 'q' to quit.")
while cap.isOpened():
    # Read one frame from the video.
    ret, frame = cap.read()
    if not ret:
        print("End of video.")
        break
        
    # Run your custom model on the current frame. The model will find objects.
    results = model(frame)
    
    # The 'plot()' method is a handy function that automatically draws
    # the bounding boxes and labels on the frame for you.
    annotated_frame = results[0].plot()
    
    # Display the frame with the detections in a window named "Custom YOLOv8 Detection".
    cv2.imshow("Custom YOLOv8 Detection", annotated_frame)
    
    # Wait for 1 millisecond. If the user presses the 'q' key on the keyboard, break the loop.
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break
        
# Clean up: release the video file and close all OpenCV windows.
cap.release()
cv2.destroyAllWindows()
print("Script finished.")