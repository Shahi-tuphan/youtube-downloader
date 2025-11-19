from flask import Flask, request, send_file, render_template, jsonify
import yt_dlp
import os
import uuid
import threading
import time

app = Flask(__name__)

# Dictionary to store progress for each unique download session
download_progress = {}
DOWNLOAD_DIR = "downloads"

# Ensure the downloads directory exists
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

def progress_hook(d, session_id):
    """Callback function for yt-dlp to update download progress."""
    if session_id not in download_progress:
        return
        
    if d['status'] == 'downloading':
        download_progress[session_id].update({
            "status": "downloading",
            "progress": d.get('_percent_str', "0%")
        })
    elif d['status'] == 'finished':
        download_progress[session_id].update({
            "status": "finished",
            "progress": "100%"
        })
        # Store the filename for later use
        # NOTE: We now get the actual filename from yt-dlp, as we are not converting.
        filename = d['filename']
        download_progress[session_id]["filename"] = os.path.basename(filename)

def perform_download(url, session_id):
    """Performs the yt-dlp download in a separate thread."""
    # We remove the %(ext)s and rely on yt-dlp's default naming
    temp_filename = os.path.join(DOWNLOAD_DIR, f"{session_id}")
    
    # We are now just downloading the best audio without any post-processing
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": temp_filename,
        "progress_hooks": [lambda d: progress_hook(d, session_id)],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            video_title = info.get("title", "AudioTube").replace("/", "_").replace("\\", "_")
            
            # Find the actual downloaded file path and extension
            actual_file_path = ydl.prepare_filename(info, temp_filename)
            extension = info.get('ext', 'webm')
            
            # Update the final filename and path after download
            download_progress[session_id]["download_name"] = f"{video_title}.{extension}"
            download_progress[session_id]["file_path"] = actual_file_path
            
    except Exception as e:
        if session_id in download_progress:
            download_progress[session_id]["status"] = "error"
            download_progress[session_id]["error_message"] = str(e)

@app.route("/")
def home():
    """Serves the main HTML page."""
    return render_template("index.html")

@app.route("/progress/<session_id>")
def get_progress(session_id):
    """Returns the progress for a specific session ID."""
    return jsonify(download_progress.get(session_id, {"status": "error", "progress": "0%", "error_message": "Invalid session ID."}))

@app.route("/download", methods=["POST"])
def start_download():
    """Initiates the download and returns a session ID."""
    url = request.form.get("ytLink")
    if not url:
        return jsonify({"error": "No URL provided"}), 400

    session_id = str(uuid.uuid4())
    download_progress[session_id] = {"status": "starting", "progress": "0%"}
    
    # Start the download in a new thread to avoid blocking the server
    thread = threading.Thread(target=perform_download, args=(url, session_id))
    thread.daemon = True
    thread.start()
    
    return jsonify({"session_id": session_id})

@app.route("/get-file/<session_id>")
def get_file(session_id):
    """Serves the final downloaded file."""
    progress = download_progress.get(session_id)
    
    if not progress or progress.get("status") != "finished":
        return "File not ready.", 404
        
    file_path = progress["file_path"]
    download_name = progress["download_name"]

    try:
        response = send_file(file_path, as_attachment=True, download_name=download_name)
        # Clean up the progress data and file after sending
        del download_progress[session_id]
        if os.path.exists(file_path):
            os.remove(file_path)
        return response
    except FileNotFoundError:
        return "File not found.", 404
    except Exception as e:
        return f"Error sending file: {str(e)}", 500

if __name__ == "__main__":
    app.run(debug=True)