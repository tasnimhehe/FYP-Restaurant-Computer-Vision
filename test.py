from ultralytics import YOLO

model = YOLO("src/perception/tablestatus.pt")
print(model.names)
