import cv2
import time
import requests
import argparse
import uuid

parser = argparse.ArgumentParser()
parser.add_argument("--server", required=True)
parser.add_argument("--name", required=True)
args = parser.parse_args()

client_id = str(uuid.uuid4())
SERVER_URL = args.server + "/heartbeat"

cap = cv2.VideoCapture(0)
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")

present = False
detected_frames = 0
missing_frames = 0
STABLE_THRESHOLD = 5
MISSING_THRESHOLD = 10

last_send = time.time()

print("Client started, sending heartbeat to:", SERVER_URL)

while True:
    ret, frame = cap.read()
    if not ret:
        continue

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, 1.3, 5)

    if len(faces) > 0:
        detected_frames += 1
        missing_frames = 0
    else:
        detected_frames = 0
        missing_frames += 1

    if detected_frames >= STABLE_THRESHOLD:
        present = True
    elif missing_frames >= MISSING_THRESHOLD:
        present = False

    if time.time() - last_send >= 3:
        payload = {
            "client_id": client_id,
            "name": args.name,
            "present": present
        }
        try:
            res = requests.post(SERVER_URL, json=payload, timeout=3)
            print(f"[{time.strftime('%H:%M:%S')}] Sent heartbeat: present={present}")
        except Exception as e:
            print(f"Error sending heartbeat: {e}")
        last_send = time.time()

    for (x, y, w, h) in faces:
        cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 255, 0), 2)
    cv2.putText(frame, f"Detected: {present}", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0,255,0) if present else (0,0,255), 2)
    cv2.imshow("Presence Detection", frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
