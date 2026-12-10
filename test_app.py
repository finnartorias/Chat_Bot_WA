import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from database import DenkesDatabase
import main
import whatsapp_service
from whatsapp_service import (
    IncomingWAMessage,
    handle_incoming_wa_message,
    qr_bytes_to_svg_data_uri,
    read_wa_status,
    should_handle_wa_message,
    write_wa_status,
)


class WhatsAppDenkesChatbotTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self._tmpdir.name, "test_denkes.db")
        self.test_db = DenkesDatabase(self.db_path)
        self.test_db.init_db(seed=True)
        self._orig_db = main.db
        main.db = self.test_db
        main.ai_service.set_database(self.test_db)
        self.client = TestClient(main.app)

    def tearDown(self) -> None:
        main.db = self._orig_db
        main.ai_service.set_database(self._orig_db)
        self._tmpdir.cleanup()

    def test_health_check_and_denkes_portal_return_200(self) -> None:
        health_resp = self.client.get("/")
        self.assertEqual(health_resp.status_code, 200)
        data = health_resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["whatsapp_mode"], "neonize-qr (tanpa Meta Developer)")
        self.assertIn("whatsapp_session_exists", data)
        self.assertIn("wa_safe_mode", data)
        self.assertEqual(data["denkes_portal"], "/denkes")

        portal_resp = self.client.get("/denkes")
        self.assertEqual(portal_resp.status_code, 200)
        self.assertIn("Portal Kesehatan Harian Denkes", portal_resp.text)

    def test_denkes_api_create_student_without_dob_and_health_update(self) -> None:
        student_resp = self.client.post(
            "/api/students",
            json={
                "nis_nrp": "2026003",
                "nama": "Rizky Pratama",
                "barak_kamar": "Barak C - Kamar 02",
                "nama_orang_tua": "Bapak Agus",
            },
        )
        self.assertEqual(student_resp.status_code, 201)
        student_data = student_resp.json()
        self.assertEqual(student_data["tanggal_lahir"], "")

        update_resp = self.client.post(
            "/api/health-updates",
            json={
                "student_id": student_data["id"],
                "tanggal": "2026-12-10",
                "status_kesehatan": "Pemulihan",
                "suhu_tubuh": "36.8 C",
                "keluhan": "Sudah tidak demam",
                "tindakan_medis": "Vitamin lanjutan",
                "catatan_denkes": "Besok sudah boleh ikut kegiatan normal.",
                "petugas": "Serka Dimas",
            },
        )
        self.assertEqual(update_resp.status_code, 201)
        self.assertEqual(update_resp.json()["status_kesehatan"], "Pemulihan")

        missing_resp = self.client.post(
            "/api/health-updates",
            json={
                "student_id": 99999,
                "status_kesehatan": "Sehat",
            },
        )
        self.assertEqual(missing_resp.status_code, 404)

    def test_free_form_identity_detection_and_disambiguation(self) -> None:
        # 1. Tanya langsung pakai nama depan siswa -> instan tanpa Gemini
        with patch.object(main.ai_service, "_get_client") as mock_get_client:
            suhu_resp = self.client.post(
                "/test-chat",
                json={"sender": "parent-free-1", "message": "Suhu Budi berapa?"},
            )
            self.assertEqual(suhu_resp.status_code, 200)
            reply = suhu_resp.json()["reply"]
            self.assertIn("Budi Santoso", reply)
            self.assertIn("37.8 C", reply)
            mock_get_client.assert_not_called()

        # 2. Identifikasi lewat nama lengkap siswa
        full_name_resp = self.client.post(
            "/test-chat",
            json={"sender": "parent-free-2", "message": "Ahmad Fauzan"},
        )
        self.assertEqual(full_name_resp.status_code, 200)
        self.assertIn("Ahmad Fauzan", full_name_resp.json()["reply"])
        self.assertIn("2026001", full_name_resp.json()["reply"])

        # 3. Identifikasi lewat nama orang tua + pertanyaan terbuka ke Gemini
        mock_response = MagicMock()
        mock_response.text = "Ahmad bugar dan belum perlu dijenguk besok."
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "real-test-key"}),
            patch.object(main.ai_service, "_get_client", return_value=mock_client),
        ):
            ortu_resp = self.client.post(
                "/test-chat",
                json={
                    "sender": "parent-free-3",
                    "message": "Saya Bapak Hendra, apakah anak saya perlu dijenguk besok?",
                },
            )
            self.assertEqual(ortu_resp.status_code, 200)
            self.assertIn("Ahmad bugar", ortu_resp.json()["reply"])
            _, kwargs = mock_client.models.generate_content.call_args
            self.assertIn("Ahmad Fauzan", kwargs["config"].system_instruction)

        # 4. Disambiguasi jika ada 2 siswa dengan nama depan sama ("Ahmad")
        self.test_db.add_student(
            nis_nrp="2026004",
            nama="Ahmad Wijaya",
            barak_kamar="Barak D - Kamar 02",
        )
        ambig_resp = self.client.post(
            "/test-chat",
            json={"sender": "parent-free-4", "message": "Bagaimana kondisi Ahmad?"},
        )
        self.assertEqual(ambig_resp.status_code, 200)
        ambig_reply = ambig_resp.json()["reply"]
        self.assertIn("2026001", ambig_reply)
        self.assertIn("2026004", ambig_reply)
        self.assertIn("nim/nis", ambig_reply.lower())

    def test_fast_path_queries_and_fast_gemini_config(self) -> None:
        sender = "parent-wa-1"

        # NIM langsung instan tanpa memanggil Gemini
        with patch.object(main.ai_service, "_get_client") as mock_get_client:
            ok_resp = self.client.post(
                "/test-chat",
                json={"sender": sender, "message": "2026002"},
            )
            self.assertEqual(ok_resp.status_code, 200)
            self.assertIn("Budi Santoso", ok_resp.json()["reply"])

            for question, expected_text in (
                ("Suhunya berapa sekarang?", "37.8 C"),
                ("Keluhannya apa?", "Demam ringan"),
                ("Sudah diberi obat apa?", "parasetamol"),
                ("Siapa petugas yang periksa?", "Sertu Rina"),
                ("Lihat riwayat pemeriksaan", "Observasi Poliklinik"),
                ("/status", "Budi Santoso"),
            ):
                fast_resp = self.client.post(
                    "/test-chat",
                    json={"sender": sender, "message": question},
                )
                self.assertEqual(fast_resp.status_code, 200)
                self.assertIn(expected_text, fast_resp.json()["reply"])

            mock_get_client.assert_not_called()

        # Pertanyaan terbuka default memanggil Gemini dengan max_output_tokens=180 dan tanpa thinking_config
        mock_response = MagicMock()
        mock_response.text = "Kondisi Budi stabil dan terus dipantau petugas Denkes."
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        with (
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "real-test-key",
                    "GEMINI_MAX_OUTPUT_TOKENS": "180",
                    "GEMINI_THINKING_BUDGET": "-1",
                },
            ),
            patch.object(main.ai_service, "_get_client", return_value=mock_client),
        ):
            open_resp = self.client.post(
                "/test-chat",
                json={"sender": sender, "message": "Apakah Budi perlu dijenguk besok?"},
            )
            self.assertEqual(open_resp.status_code, 200)
            self.assertIn("stabil", open_resp.json()["reply"])
            _, kwargs = mock_client.models.generate_content.call_args
            cfg = kwargs["config"]
            self.assertEqual(cfg.max_output_tokens, 180)
            self.assertIsNone(cfg.thinking_config)
            self.assertIn("Budi Santoso", cfg.system_instruction)

        # Jika GEMINI_THINKING_BUDGET=0 diisi eksplisit tetap diteruskan, dan auto-fallback jika 400 INVALID_ARGUMENT
        mock_client_explicit = MagicMock()
        mock_client_explicit.models.generate_content.return_value = mock_response
        with (
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "real-test-key",
                    "GEMINI_MAX_OUTPUT_TOKENS": "180",
                    "GEMINI_THINKING_BUDGET": "0",
                },
            ),
            patch.object(main.ai_service, "_get_client", return_value=mock_client_explicit),
        ):
            explicit_resp = self.client.post(
                "/test-chat",
                json={"sender": sender, "message": "Apakah Budi sudah boleh pulang?"},
            )
            self.assertEqual(explicit_resp.status_code, 200)
            _, kwargs = mock_client_explicit.models.generate_content.call_args
            self.assertEqual(kwargs["config"].thinking_config.thinking_budget, 0)

        mock_client_fallback = MagicMock()
        mock_client_fallback.models.generate_content.side_effect = [
            Exception("400 INVALID_ARGUMENT"),
            mock_response,
        ]
        with (
            patch.dict(
                os.environ,
                {
                    "GEMINI_API_KEY": "real-test-key",
                    "GEMINI_THINKING_BUDGET": "0",
                },
            ),
            patch.object(main.ai_service, "_get_client", return_value=mock_client_fallback),
        ):
            fallback_resp = self.client.post(
                "/test-chat",
                json={"sender": sender, "message": "Apakah Budi perlu istirahat tambahan?"},
            )
            self.assertEqual(fallback_resp.status_code, 200)
            self.assertIn("stabil", fallback_resp.json()["reply"])
            self.assertEqual(mock_client_fallback.models.generate_content.call_count, 2)
            _, second_kwargs = mock_client_fallback.models.generate_content.call_args_list[1]
            self.assertIsNone(second_kwargs["config"].thinking_config)

        logout_resp = self.client.post(
            "/test-chat",
            json={"sender": sender, "message": "/keluar"},
        )
        self.assertEqual(logout_resp.status_code, 200)
        self.assertIsNone(main.ai_service.get_verified_student_id(sender))

    def test_general_health_only_mode_without_nim(self) -> None:
        # 1. Sapaan biasa mengembalikan panduan sambutan tanpa memanggil Gemini
        with patch.object(main.ai_service, "_get_client") as mock_get_client:
            greet_resp = self.client.post(
                "/test-chat",
                json={"sender": "health-only-1", "message": "Halo"},
            )
            self.assertEqual(greet_resp.status_code, 200)
            self.assertIn("selamat datang", greet_resp.json()["reply"].lower())
            self.assertIn("dunia kesehatan", greet_resp.json()["reply"].lower())

            # 2. NIM tidak terdaftar langsung ditolak sopan tanpa memanggil Gemini
            bad_nim_resp = self.client.post(
                "/test-chat",
                json={"sender": "health-only-1", "message": "9999999"},
            )
            self.assertEqual(bad_nim_resp.status_code, 200)
            self.assertIn("belum terdaftar", bad_nim_resp.json()["reply"].lower())
            mock_get_client.assert_not_called()

        # 3. Pertanyaan kesehatan umum tanpa NIM memanggil Gemini dengan aturan khusus kesehatan
        mock_response = MagicMock()
        mock_response.text = "Untuk demam ringan, perbanyak minum air putih dan istirahat."
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "real-test-key"}),
            patch.object(main.ai_service, "_get_client", return_value=mock_client),
        ):
            health_resp = self.client.post(
                "/test-chat",
                json={
                    "sender": "health-only-2",
                    "message": "Cara meredakan demam ringan?",
                },
            )
            self.assertEqual(health_resp.status_code, 200)
            self.assertIn("demam ringan", health_resp.json()["reply"].lower())
            _, kwargs = mock_client.models.generate_content.call_args
            sys_prompt = kwargs["config"].system_instruction.lower()
            self.assertIn("hanya melayani pertanyaan seputar dunia kesehatan", sys_prompt)
            self.assertIn("tolak dengan sopan", sys_prompt)

    def test_wa_safe_mode_and_whitelist_routing(self) -> None:
        # Chat pribadi biasa dari teman/keluarga diabaikan saat safe_mode=True
        casual_msg = IncomingWAMessage(
            sender_id="628111@s.whatsapp.net",
            chat_id="628111@s.whatsapp.net",
            text="Lagi di mana?",
            is_group=False,
        )
        self.assertFalse(
            should_handle_wa_message(casual_msg, ai_service=main.ai_service, safe_mode=True)
        )
        self.assertIsNone(
            handle_incoming_wa_message(casual_msg, ai_service=main.ai_service, safe_mode=True)
        )

        # Pertanyaan bebas yang menyebut nama siswa ("Suhu Budi berapa?") diproses & langsung dijawab
        budi_msg = IncomingWAMessage(
            sender_id="628111@s.whatsapp.net",
            chat_id="628111@s.whatsapp.net",
            text="Suhu Budi berapa?",
            is_group=False,
        )
        self.assertTrue(
            should_handle_wa_message(budi_msg, ai_service=main.ai_service, safe_mode=True)
        )
        tanya_msg = IncomingWAMessage(
            sender_id="628111@s.whatsapp.net",
            chat_id="628111@s.whatsapp.net",
            text="tanya cara meredakan demam",
            is_group=False,
        )
        self.assertTrue(
            should_handle_wa_message(tanya_msg, ai_service=main.ai_service, safe_mode=True)
        )
        budi_reply = handle_incoming_wa_message(
            budi_msg, ai_service=main.ai_service, safe_mode=True
        )
        self.assertIsNotNone(budi_reply)
        self.assertIn("37.8 C", budi_reply)

        # Setelah /keluar, chat biasa kembali diabaikan
        handle_incoming_wa_message(
            IncomingWAMessage(
                sender_id="628111@s.whatsapp.net",
                chat_id="628111@s.whatsapp.net",
                text="/keluar",
                is_group=False,
            ),
            ai_service=main.ai_service,
            safe_mode=True,
        )
        self.assertIsNone(
            handle_incoming_wa_message(
                IncomingWAMessage(
                    sender_id="628111@s.whatsapp.net",
                    chat_id="628111@s.whatsapp.net",
                    text="Halo bro",
                    is_group=False,
                ),
                ai_service=main.ai_service,
                safe_mode=True,
            )
        )

        # Whitelist allowed_numbers memblokir nomor lain dan mengizinkan nomor terdaftar
        self.assertIsNone(
            handle_incoming_wa_message(
                IncomingWAMessage(
                    sender_id="628999@s.whatsapp.net",
                    chat_id="628999@s.whatsapp.net",
                    text="2026001",
                    is_group=False,
                ),
                ai_service=main.ai_service,
                safe_mode=True,
                allowed_numbers=("6281254941356",),
            )
        )
        allowed_reply = handle_incoming_wa_message(
            IncomingWAMessage(
                sender_id="6281254941356@s.whatsapp.net",
                chat_id="6281254941356@s.whatsapp.net",
                text="2026001",
                is_group=False,
            ),
            ai_service=main.ai_service,
            safe_mode=True,
            allowed_numbers=("6281254941356",),
        )
        self.assertIsNotNone(allowed_reply)
        self.assertIn("Ahmad Fauzan", allowed_reply)

        # Di grup, obrolan biasa diabaikan; !denkes mengarahkan ke chat pribadi
        self.assertIsNone(
            handle_incoming_wa_message(
                IncomingWAMessage(
                    sender_id="628111@s.whatsapp.net",
                    chat_id="120363001@g.us",
                    text="Pagi semuanya",
                    is_group=True,
                ),
                ai_service=main.ai_service,
            )
        )
        group_reply = handle_incoming_wa_message(
            IncomingWAMessage(
                sender_id="628111@s.whatsapp.net",
                chat_id="120363001@g.us",
                text="!denkes cek",
                is_group=True,
            ),
            ai_service=main.ai_service,
        )
        self.assertIsNotNone(group_reply)
        self.assertIn("chat pribadi", group_reply.lower())

    def test_wa_qr_status_storage_and_endpoint(self) -> None:
        status_path = os.path.join(self._tmpdir.name, "wa_status.json")
        with patch.object(whatsapp_service, "WA_STATUS_FILE", status_path):
            initial_resp = self.client.get("/api/wa-status")
            self.assertEqual(initial_resp.status_code, 200)
            self.assertEqual(initial_resp.json()["status"], "idle")

            qr_uri = qr_bytes_to_svg_data_uri(b"sample-whatsapp-qr-payload")
            self.assertTrue(qr_uri.startswith("data:image/svg+xml"))

            write_wa_status("qr", qr_data_uri=qr_uri)
            saved = read_wa_status()
            self.assertEqual(saved["status"], "qr")
            self.assertEqual(saved["qr_data_uri"], qr_uri)

            qr_resp = self.client.get("/api/wa-status")
            self.assertEqual(qr_resp.status_code, 200)
            self.assertEqual(qr_resp.json()["status"], "qr")
            self.assertEqual(qr_resp.json()["qr_data_uri"], qr_uri)

            write_wa_status("connected", qr_data_uri="")
            conn_resp = self.client.get("/api/wa-status")
            self.assertEqual(conn_resp.status_code, 200)
            self.assertEqual(conn_resp.json()["status"], "connected")
            self.assertEqual(conn_resp.json()["qr_data_uri"], "")


if __name__ == "__main__":
    unittest.main()
