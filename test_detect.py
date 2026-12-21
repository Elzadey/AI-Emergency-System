from ultralytics import YOLO
import sys, glob
model = YOLO(sys.argv[1])
for p in glob.glob(sys.argv[2] + "/cctv-*.png"):
    r = model(p, conf=0.25, verbose=False)[0]
    print(p, "detections:", len(r.boxes), [model.names[int(c)] for c in r.boxes.cls])
    r.save(filename=p.replace(".png", "_det.png"))
