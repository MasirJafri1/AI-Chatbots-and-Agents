import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from PyPDF2 import PdfWriter
from PyPDF2.generic import DecodedStreamObject, DictionaryObject, NameObject

import app


class NamedPDF(io.BytesIO):
    def __init__(self, name, texts):
        writer = PdfWriter()
        for text in texts:
            writer.add_blank_page(width=612, height=792)
            page = writer.pages[-1]
            font = DictionaryObject({
                NameObject('/Type'): NameObject('/Font'),
                NameObject('/Subtype'): NameObject('/Type1'),
                NameObject('/BaseFont'): NameObject('/Helvetica'),
            })
            page[NameObject('/Resources')] = DictionaryObject({
                NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})
            })
            stream = DecodedStreamObject()
            stream.set_data(f'BT /F1 12 Tf 40 700 Td ({text}) Tj ET'.encode())
            page[NameObject('/Contents')] = writer._add_object(stream)
        super().__init__()
        writer.write(self)
        self.seek(0)
        self.name = name


class DeterministicEmbeddings(Embeddings):
    @staticmethod
    def vector(text):
        return [float('deadline' in text.lower()), float('budget' in text.lower()), 0.1]

    def embed_documents(self, texts):
        return [self.vector(text) for text in texts]

    def embed_query(self, text):
        return self.vector(text)


class FakeModel:
    def __init__(self, output):
        self.output = output
        self.prompt = None

    def invoke(self, prompt):
        self.prompt = prompt
        return SimpleNamespace(content=self.output)


class CitationTests(unittest.TestCase):
    def setUp(self):
        self.docs = app.get_pdf_text([
            NamedPDF('project-guide.pdf', ['Intro', 'Budget 20', 'Deadline 15 March']),
            NamedPDF('other.pdf', ['Other budget'])
        ])

    def test_pdf_filename_and_one_based_page(self):
        self.assertEqual(self.docs[2].metadata, {'filename': 'project-guide.pdf', 'page': 3})
        self.assertEqual(self.docs[3].metadata, {'filename': 'other.pdf', 'page': 1})

    def test_blank_page_preserves_numbering(self):
        docs = app.get_pdf_text([NamedPDF('blank.pdf', ['', 'Deadline'])])
        self.assertEqual([d.metadata['page'] for d in docs], [2])

    def test_chunk_metadata(self):
        pages = [Document(page_content='deadline information ' * 20, metadata={'filename': 'a.pdf', 'page': 4})]
        chunks = app.get_text_chunks(pages, chunk_size=40, chunk_overlap=5)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(c.metadata == pages[0].metadata for c in chunks))

    def test_faiss_actual_retrieval(self):
        db = app.get_vector_store(app.get_text_chunks(self.docs), DeterministicEmbeddings())
        result = db.similarity_search('deadline', k=1)[0]
        self.assertEqual(result.metadata, self.docs[2].metadata)

    def test_answer_only_known_evidence_ids(self):
        _, evidence = app.build_context([self.docs[2]])
        answer, sources = app.parse_answer('{"answer":"15 March","citations":["S1","S999",null]}', evidence)
        self.assertEqual(answer, '15 March')
        self.assertEqual(sources, [('project-guide.pdf', 3, 'Deadline 15 March')])

    def test_no_fabricated_citations(self):
        _, evidence = app.build_context([self.docs[2]])
        self.assertEqual(app.parse_answer('{"answer":"Wrong","citations":["S999"]}', evidence), (app.NO_ANSWER, []))

    def test_invalid_json_fails_closed(self):
        self.assertEqual(app.parse_answer('not json', {}), (app.NO_ANSWER, []))

    def test_no_answer_ignores_valid_source(self):
        _, evidence = app.build_context([self.docs[2]])
        raw = json.dumps({'answer': app.NO_ANSWER, 'citations': ['S1']})
        self.assertEqual(app.parse_answer(raw, evidence), (app.NO_ANSWER, []))

    def test_missing_metadata_ignored(self):
        _, evidence = app.build_context([Document(page_content='old index')])
        self.assertEqual(evidence, {})
        with self.assertRaises(ValueError):
            app.get_vector_store([], DeterministicEmbeddings())

    def test_end_to_end_mock_model_actual_faiss(self):
        db = app.get_vector_store(app.get_text_chunks(self.docs), DeterministicEmbeddings())
        model = FakeModel('{"answer":"15 March","citations":["S1"]}')
        answer, sources = app.answer_question('deadline', db, model)
        self.assertEqual(answer, '15 March')
        self.assertEqual(sources[0][:2], ('project-guide.pdf', 3))
        self.assertIn('Deadline 15 March', model.prompt)

    def test_streamlit_without_index(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(Path(app.__file__).resolve())).run()
        self.assertFalse(at.exception)
        at.text_input[0].set_value('deadline').run()
        self.assertIn('Upload and process PDFs first', at.info[0].value)

    def test_streamlit_source_display(self):
        from streamlit.testing.v1 import AppTest
        db = app.get_vector_store(app.get_text_chunks(self.docs), DeterministicEmbeddings())
        at = AppTest.from_file(str(Path(app.__file__).resolve())).run()
        at.session_state['pdf_index'] = db
        with patch('langchain_google_genai.ChatGoogleGenerativeAI', return_value=FakeModel('{"answer":"15 March","citations":["S1"]}')):
            at.text_input[0].set_value('deadline').run()
        self.assertFalse(at.exception)
        self.assertEqual(at.expander[0].label, 'project-guide.pdf, page 3')


if __name__ == '__main__':
    unittest.main()
