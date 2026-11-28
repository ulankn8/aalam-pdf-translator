# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

from service import DocumentService,read_file,write_file,validate_plan
from layout_worker import segment_id,preflight


class FileBoundaryTests(unittest.TestCase):
    def test_completed_jobs_do_not_starve_later_uploads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);service=DocumentService(root/'spool',root/'work',root/'assets','test-image')
            for _ in range(9):
                done=service.spool/str(uuid.uuid4());done.mkdir()
                (done/'task.json').write_text('{}')
                (done/'state.json').write_text('{"status":"DONE"}')
            pending=service.spool/str(uuid.uuid4());pending.mkdir()
            (pending/'task.json').write_text('{}')
            with patch.object(service,'process') as process:
                service.tick()
                process.assert_called_once_with(pending)

    def test_partial_upload_is_not_processed_or_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);service=DocumentService(root/'spool',root/'work',root/'assets','test-image')
            job=service.spool/str(uuid.uuid4());job.mkdir()
            (job/'input.pdf').write_bytes(b'upload in progress')
            with patch.object(service,'stage') as stage:
                service.tick()
                stage.assert_not_called()
            self.assertFalse((job/'state.json').exists())

    def test_symlinks_and_oversized_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'secret').write_text('private')
            (root/'alias').symlink_to(root/'secret')
            with self.assertRaises(OSError): read_file(root,'alias',100)
            with self.assertRaises(ValueError): read_file(root,'secret',2)
            with self.assertRaises(ValueError): read_file(root,'../secret',100)
            self.assertEqual(b'private',read_file(root,'secret',10))

    def test_output_replaces_a_link_without_writing_its_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'secret').write_text('private');(root/'state').symlink_to(root/'secret')
            write_file(root,'state',b'result')
            self.assertEqual('private',(root/'secret').read_text())
            self.assertFalse((root/'state').is_symlink())
            self.assertEqual(b'result',read_file(root,'state',100))

    def test_parser_plan_cannot_change_identity_or_exceed_limits(self):
        content=b'synthetic';plan={'version':'pdf-layout-v1','sha256':hashlib.sha256(content).hexdigest(),
                                 'source':'en','target':'ru','pages':1,'segments':[{'id':segment_id('Item'),'text':'Item'}]}
        self.assertEqual(['Item'],validate_plan(plan,content,'en','ru'))
        for modified in ({**plan,'pages':100},{**plan,'sha256':'wrong'},
                         {**plan,'segments':plan['segments']*201}, {**plan,'source':'zh'}):
            with self.assertRaises(ValueError): validate_plan(modified,content,'en','ru')

    def test_no_translation_request_before_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);service=DocumentService(root/'spool',root/'work',root/'assets','test-image')
            job=service.spool/str(uuid.uuid4());job.mkdir()
            import time
            (job/'task.json').write_text(json.dumps({'source':'en','target':'ru','expires':time.time()+600}))
            content=b'fixture';(job/'input.pdf').write_bytes(content)
            plan={'version':'pdf-layout-v1','sha256':hashlib.sha256(content).hexdigest(),'source':'en','target':'ru',
                  'pages':1,'segments':[{'id':segment_id('Item'),'text':'Item'}]}
            with patch.object(service,'stage',return_value={'plan':plan}): service.tick()
            self.assertEqual('REVIEW',json.loads((job/'state.json').read_text())['status'])
            self.assertFalse((job/'translation-request.json').exists())
            (job/'approve').touch();service.tick()
            self.assertEqual({'source':'en','target':'ru','texts':['Item']},json.loads((job/'translation-request.json').read_text()))

    def test_active_pdf_actions_and_encoded_names_are_rejected(self):
        import pymupdf as fitz
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('OpenAction','AA'):
                path=Path(tmp)/(name+'.pdf')
                with fitz.open() as doc:
                    doc.new_page().insert_text((40,80),'Synthetic native text document for security testing.')
                    doc.xref_set_key(doc.pdf_catalog(),name,'<< /S /JavaScript /JS (app.alert\\(1\\)) >>')
                    doc.save(path)
                with self.assertRaisesRegex(ValueError,'Active PDF'): preflight(path)
