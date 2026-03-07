import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), 'transcript.db')

class DatabaseService:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Creates tables if they don't exist."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Meetings table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS meetings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT,
                    start_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                    end_time DATETIME
                )
            ''')
            
            # Speakers table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS speakers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meeting_id INTEGER,
                    label TEXT,
                    name TEXT,
                    FOREIGN KEY (meeting_id) REFERENCES meetings (id)
                )
            ''')
            
            # Transcripts table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS transcripts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    meeting_id INTEGER,
                    speaker_id INTEGER,
                    text TEXT,
                    start_offset REAL,
                    end_offset REAL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (meeting_id) REFERENCES meetings (id),
                    FOREIGN KEY (speaker_id) REFERENCES speakers (id)
                )
            ''')
            conn.commit()

    def start_meeting(self, topic="New Meeting"):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO meetings (topic) VALUES (?)", (topic,))
            conn.commit()
            return cursor.lastrowid

    def end_meeting(self, meeting_id):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE meetings SET end_time = CURRENT_TIMESTAMP WHERE id = ?", (meeting_id,))
            conn.commit()

    def add_speaker(self, meeting_id, label, name=None):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO speakers (meeting_id, label, name)
                VALUES (?, ?, ?)
            ''', (meeting_id, label, name or label))
            conn.commit()
            return cursor.lastrowid
            
    def get_or_create_speaker(self, meeting_id, label):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM speakers WHERE meeting_id = ? AND label = ?", (meeting_id, label))
            row = cursor.fetchone()
            if row:
                return row[0]
            else:
                return self.add_speaker(meeting_id, label)

    def add_transcript_chunk(self, meeting_id, speaker_label, text, start_offset, end_offset):
        speaker_id = self.get_or_create_speaker(meeting_id, speaker_label)
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO transcripts (meeting_id, speaker_id, text, start_offset, end_offset)
                VALUES (?, ?, ?, ?, ?)
            ''', (meeting_id, speaker_id, text, start_offset, end_offset))
            conn.commit()
            return cursor.lastrowid

    def get_full_transcript(self, meeting_id):
        """Returns the full ordered transcript for a meeting as a single string block."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT s.name, t.text, t.start_offset, t.end_offset
                FROM transcripts t
                LEFT JOIN speakers s ON t.speaker_id = s.id
                WHERE t.meeting_id = ?
                ORDER BY t.start_offset ASC
            ''', (meeting_id,))
            rows = cursor.fetchall()
            
            output = []
            for row in rows:
                speaker, text, start_offset, end_offset = row
                # Convert offsets to mm:ss format ideally, keeping simple for now
                time_str = f"[{start_offset:.1f}s - {end_offset:.1f}s]"
                output.append(f"{time_str} {speaker}: {text}")
                
            return "\n".join(output)

if __name__ == "__main__":
    db = DatabaseService()
    print("Database Initialized at:", DB_PATH)
