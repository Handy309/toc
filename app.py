import base64
from flask import Flask, render_template, request, jsonify
import pdfplumber
import re
import os
from werkzeug.utils import secure_filename
import string

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

current_pdf_filename = None

# ======================
# Dynamic DFA
# ======================
class DynamicDFA:
    def __init__(self, target_word):
        self.target = target_word.lower()
        self.state = 0
        self.final_state = len(self.target)
        self.alphabet = sorted(list(set(self.target + string.ascii_lowercase)))

    def get_next_state_for_char(self, current_q, char_input):
        char_input = char_input.lower()
        if current_q < self.final_state and char_input == self.target[current_q]:
            return current_q + 1
        else:
            current_str = self.target[:current_q] + char_input
            for i in range(len(current_str) - 1, 0, -1):
                if self.target.startswith(current_str[-i:]):
                    return i
            return 0

    def transition(self, char):
        self.state = self.get_next_state_for_char(self.state, char)

    def is_accepting(self):
        return self.state == self.final_state

    def get_transition_table(self):
        transitions = []
        for q in range(self.final_state + 1):
            for c in self.alphabet:
                nxt = self.get_next_state_for_char(q, c)
                transitions.append({'from': q, 'to': nxt, 'label': c})
        return transitions


# ============================
# Search
# ============================
def run_custom_dfa_search_paginated(pdf_path, search_query):
    dfa = DynamicDFA(search_query)
    matches = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for i, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                words = text.split()
                for word in words:
                    dfa.state = 0
                    for char in word:
                        dfa.transition(char)
                        if dfa.is_accepting():
                            matches.append({'text': word, 'page': i + 1})
                            break
    except Exception as e:
        print(e)
    return matches


def run_regex_search_paginated(pdf_path, pattern):
    results = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for i, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                for m in re.finditer(pattern, text, re.IGNORECASE):
                    start = max(0, m.start() - 30)
                    end = min(len(text), m.end() + 30)
                    snippet = text[start:end].replace("\n", " ")
                    snippet = snippet.replace(m.group(), f"<mark>{m.group()}</mark>")
                    results.append({'text': snippet, 'page': i + 1})
                    if len(results) >= 50:
                        break
                if len(results) >= 50:
                    break
    except:
        return [{'text': 'Invalid regex', 'page': 0}]
    return results


# ============================
# Routes
# ============================
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/get_pdf_content')
def get_pdf_content():
    filename = request.args.get('name')
    if not filename:
        return jsonify({'error': 'No filename'}), 400
    path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    if not os.path.exists(path):
        return jsonify({'error': 'Not found'}), 404

    with open(path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode()
    return jsonify({'pdf_base64': encoded})


@app.route('/search', methods=['POST'])
def search():
    global current_pdf_filename

    if 'file' in request.files:
        file = request.files['file']
        if file.filename != "":
            filename = secure_filename(file.filename)
            path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(path)
            current_pdf_filename = filename
        else:
            if not current_pdf_filename:
                return jsonify({'error': 'Upload a file first'})
            path = os.path.join(app.config['UPLOAD_FOLDER'], current_pdf_filename)
    else:
        if not current_pdf_filename:
            return jsonify({'error': 'Upload a file first'})
        path = os.path.join(app.config['UPLOAD_FOLDER'], current_pdf_filename)

    query = request.form.get('query')
    method = request.form.get('method')

    if not query:
        return jsonify({'error': 'Enter query'})

    if method == 'dfa':
        dfa_instance = DynamicDFA(query)
        raw = run_custom_dfa_search_paginated(path, query)
        matches = [{'snippet': f"<b>{m['text']}</b>", 'page': m['page']} for m in raw]
        transitions = dfa_instance.get_transition_table()
    else:
        raw = run_regex_search_paginated(path, query)
        matches = [{'snippet': m['text'], 'page': m['page']} for m in raw]
        transitions = []

    return jsonify({
        'matches': matches[:50],
        'count': len(matches),
        'pdf_filename': current_pdf_filename,
        'dfa_transitions': transitions,
        'dfa_final_state': len(query)
    })


if __name__ == "__main__":
    app.run(debug=True, port=5000)
