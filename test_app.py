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
    MessageRateLimiter,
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

    def _onboard(self, sender: str, name: str = "Ibu Ani") -> dict[str, str]:
        ask_resp = self.client.post(
            "/test-chat", json={"sender": sender, "message": "Halo"}
        )
        self.assertEqual(ask_resp.status_code, 200)
        self.assertIn("sebutkan *nama bapak/ibu*", ask_resp.json()["reply"].lower())

        menu_resp = self.client.post(
            "/test-chat", json={"sender": sender, "message": name}
        )
        self.assertEqual(menu_resp.status_code, 200)
        return menu_resp.json()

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

    def test_first_message_always_shows_welcome_and_menu_navigation(self) -> None:
        from ai_service import _build_opening_greeting

        self.assertIn("pagi", _build_opening_greeting("Halo", hour=9))
        self.assertIn("siang", _build_opening_greeting("Halo", hour=13))
        self.assertIn("sore", _build_opening_greeting("Halo", hour=16))
        self.assertIn("malam", _build_opening_greeting("Halo", hour=20))
        self.assertTrue(_build_opening_greeting("Assalamualaikum").startswith("Waalaikumsalam"))

        with patch.object(main.ai_service, "_get_client") as mock_get_client:
            # 1. Pesan pertama apa saja meminta nama Bapak/Ibu dengan salam kontekstual
            for idx, first_text in enumerate(("Permisi", "P", "Assalamualaikum"), start=1):
                sender = f"new-parent-{idx}"
                resp = self.client.post(
                    "/test-chat",
                    json={"sender": sender, "message": first_text},
                )
                self.assertEqual(resp.status_code, 200)
                reply = resp.json()["reply"]
                if first_text == "Assalamualaikum":
                    self.assertTrue(reply.startswith("Waalaikumsalam"))
                else:
                    self.assertTrue(reply.startswith("Halo, selamat"))
                self.assertIn("Selamat datang di Layanan Informasi Kesehatan Denkes", reply)
                self.assertIn("layanan resmi", reply.lower())
                self.assertNotIn("bot ini", reply.lower())
                self.assertIn("sebutkan *nama bapak/ibu*", reply.lower())

            # 2. Nama tidak valid ("123") diminta ulang dengan sopan
            nav_sender = "new-parent-1"
            invalid_name = self.client.post(
                "/test-chat", json={"sender": nav_sender, "message": "123"}
            )
            self.assertEqual(invalid_name.status_code, 200)
            self.assertIn("nama bapak/ibu", invalid_name.json()["reply"].lower())

            # 3. Nama umum ("Ibu Ani") disapa dan menampilkan Daftar Menu
            greeted = self.client.post(
                "/test-chat", json={"sender": nav_sender, "message": "Ibu Ani"}
            )
            self.assertEqual(greeted.status_code, 200)
            greeted_reply = greeted.json()["reply"]
            self.assertIn("Terima kasih, *Ibu Ani*", greeted_reply)
            self.assertIn("Daftar Menu:", greeted_reply)
            self.assertIn("1. Cek Kondisi Kesehatan Siswa", greeted_reply)
            self.assertIn("2. Tanya Seputar Dunia Kesehatan", greeted_reply)
            self.assertIn("3. Akhiri Sesi", greeted_reply)

            r1 = self.client.post("/test-chat", json={"sender": nav_sender, "message": "1"})
            self.assertEqual(r1.status_code, 200)
            self.assertIn("nama siswa", r1.json()["reply"].lower())

            r2 = self.client.post("/test-chat", json={"sender": nav_sender, "message": "2"})
            self.assertEqual(r2.status_code, 200)
            self.assertIn("dunia kesehatan", r2.json()["reply"].lower())

            r_menu = self.client.post("/test-chat", json={"sender": nav_sender, "message": "menu"})
            self.assertEqual(r_menu.status_code, 200)
            self.assertIn("Terima kasih, *Ibu Ani*", r_menu.json()["reply"])
            self.assertIn("Daftar Menu:", r_menu.json()["reply"])

            r3 = self.client.post("/test-chat", json={"sender": nav_sender, "message": "3"})
            self.assertEqual(r3.status_code, 200)
            self.assertIn("diakhiri", r3.json()["reply"].lower())
            self.assertFalse(main.ai_service.has_active_session(nav_sender))

            # Pesan berikutnya setelah keluar kembali meminta nama Bapak/Ibu
            again = self.client.post(
                "/test-chat",
                json={"sender": nav_sender, "message": "Halo lagi"},
            )
            self.assertEqual(again.status_code, 200)
            self.assertIn("sebutkan *nama bapak/ibu*", again.json()["reply"].lower())

            # 4. Nama orang tua saat onboarding tidak auto-link siswa; menu 1 wajib meminta nama siswa / NIS
            linked_sender = "new-parent-2"
            linked_menu = self.client.post(
                "/test-chat", json={"sender": linked_sender, "message": "Saya Bapak Hendra"}
            )
            self.assertEqual(linked_menu.status_code, 200)
            linked_reply = linked_menu.json()["reply"]
            self.assertIn("Terima kasih, *Bapak Hendra*", linked_reply)
            self.assertNotIn("Ahmad Fauzan", linked_reply)
            self.assertIsNone(main.ai_service.get_verified_student_id(linked_sender))

            quick_one = self.client.post(
                "/test-chat", json={"sender": linked_sender, "message": "1"}
            )
            self.assertEqual(quick_one.status_code, 200)
            self.assertIn("nama siswa", quick_one.json()["reply"].lower())
            self.assertNotIn("Ahmad Fauzan", quick_one.json()["reply"])

            student_lookup = self.client.post(
                "/test-chat", json={"sender": linked_sender, "message": "2026001"}
            )
            self.assertEqual(student_lookup.status_code, 200)
            self.assertIn("Ahmad Fauzan", student_lookup.json()["reply"])
            self.assertIn("Sehat", student_lookup.json()["reply"])
            mock_get_client.assert_not_called()

    def test_free_form_identity_detection_and_disambiguation(self) -> None:
        # 1. Tanya langsung pakai nama depan siswa (setelah onboarding nama) -> instan tanpa Gemini
        with patch.object(main.ai_service, "_get_client") as mock_get_client:
            self._onboard("parent-free-1")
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
        self._onboard("parent-free-2")
        full_name_resp = self.client.post(
            "/test-chat",
            json={"sender": "parent-free-2", "message": "Ahmad Fauzan"},
        )
        self.assertEqual(full_name_resp.status_code, 200)
        self.assertIn("Ahmad Fauzan", full_name_resp.json()["reply"])
        self.assertIn("2026001", full_name_resp.json()["reply"])
        self.assertIn("kembali ke menu utama", full_name_resp.json()["reply"].lower())
        self.assertIsNotNone(main.ai_service.get_verified_student_id("parent-free-2"))

        # Kembali ke menu utama dengan "0" atau "kembali" mereset siswa aktif tapi menjaga nama & sesi aktif
        back_resp = self.client.post(
            "/test-chat",
            json={"sender": "parent-free-2", "message": "0"},
        )
        self.assertEqual(back_resp.status_code, 200)
        self.assertIn("Terima kasih, *Ibu Ani*", back_resp.json()["reply"])
        self.assertIn("Daftar Menu:", back_resp.json()["reply"])
        self.assertIsNone(main.ai_service.get_verified_student_id("parent-free-2"))
        self.assertTrue(main.ai_service.has_active_session("parent-free-2"))

        # Cek lagi lalu kembali dengan kata "kembali"
        self.client.post(
            "/test-chat",
            json={"sender": "parent-free-2", "message": "2026002"},
        )
        self.assertIsNotNone(main.ai_service.get_verified_student_id("parent-free-2"))
        back_word_resp = self.client.post(
            "/test-chat",
            json={"sender": "parent-free-2", "message": "kembali"},
        )
        self.assertEqual(back_word_resp.status_code, 200)
        self.assertIn("Daftar Menu:", back_word_resp.json()["reply"])
        self.assertIsNone(main.ai_service.get_verified_student_id("parent-free-2"))
        self.assertTrue(main.ai_service.has_active_session("parent-free-2"))

        # 3. Identifikasi lewat nama orang tua + pertanyaan terbuka ke Gemini
        mock_response = MagicMock()
        mock_response.text = "Ahmad bugar dan belum perlu dijenguk besok."
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        self._onboard("parent-free-3", name="Ibu Dewi")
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
            self.assertIn("Ibu Dewi", kwargs["config"].system_instruction)

        # 4. Disambiguasi jika ada 2 siswa dengan nama depan sama ("Ahmad")
        self.test_db.add_student(
            nis_nrp="2026004",
            nama="Ahmad Wijaya",
            barak_kamar="Barak D - Kamar 02",
        )
        self._onboard("parent-free-4")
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

        # Onboarding nama menampilkan menu, lalu NIM langsung instan tanpa memanggil Gemini
        with patch.object(main.ai_service, "_get_client") as mock_get_client:
            intro_data = self._onboard(sender)
            self.assertIn("Daftar Menu:", intro_data["reply"])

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
        # 1. Onboarding nama menampilkan sambutan + menu tanpa memanggil Gemini
        with patch.object(main.ai_service, "_get_client") as mock_get_client:
            menu_data = self._onboard("health-only-1")
            self.assertIn("terima kasih", menu_data["reply"].lower())
            self.assertIn("daftar menu:", menu_data["reply"].lower())

            # 2. NIM tidak terdaftar langsung ditolak sopan tanpa memanggil Gemini
            bad_nim_resp = self.client.post(
                "/test-chat",
                json={"sender": "health-only-1", "message": "9999999"},
            )
            self.assertEqual(bad_nim_resp.status_code, 200)
            self.assertIn("belum terdaftar", bad_nim_resp.json()["reply"].lower())
            mock_get_client.assert_not_called()

        # 3. Pertanyaan kesehatan umum tanpa NIM (setelah onboarding nama) memanggil Gemini dengan aturan khusus kesehatan
        mock_response = MagicMock()
        mock_response.text = "Untuk demam ringan, perbanyak minum air putih dan istirahat."
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        self._onboard("health-only-2")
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

        # Pesan dengan pemicu atau nama siswa lolos safe_mode=True: minta nama -> kirim nama -> jawab pertanyaan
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
        first_reply = handle_incoming_wa_message(
            budi_msg, ai_service=main.ai_service, safe_mode=True
        )
        self.assertIsNotNone(first_reply)
        self.assertIn("sebutkan *nama bapak/ibu*", first_reply.lower())

        name_reply = handle_incoming_wa_message(
            IncomingWAMessage(
                sender_id="628111@s.whatsapp.net",
                chat_id="628111@s.whatsapp.net",
                text="Ibu Ani",
                is_group=False,
            ),
            ai_service=main.ai_service,
            safe_mode=True,
        )
        self.assertIsNotNone(name_reply)
        self.assertIn("Daftar Menu:", name_reply)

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
                    text="Halo",
                    is_group=False,
                ),
                ai_service=main.ai_service,
                safe_mode=False,
                allowed_numbers=("6281254941356",),
            )
        )
        allowed_ask = handle_incoming_wa_message(
            IncomingWAMessage(
                sender_id="6281254941356@s.whatsapp.net",
                chat_id="6281254941356@s.whatsapp.net",
                text="Halo apa saja",
                is_group=False,
            ),
            ai_service=main.ai_service,
            safe_mode=False,
            allowed_numbers=("6281254941356",),
        )
        self.assertIsNotNone(allowed_ask)
        self.assertIn("sebutkan *nama bapak/ibu*", allowed_ask.lower())

        allowed_menu = handle_incoming_wa_message(
            IncomingWAMessage(
                sender_id="6281254941356@s.whatsapp.net",
                chat_id="6281254941356@s.whatsapp.net",
                text="Ibu Ani",
                is_group=False,
            ),
            ai_service=main.ai_service,
            safe_mode=False,
            allowed_numbers=("6281254941356",),
        )
        self.assertIsNotNone(allowed_menu)
        self.assertIn("Daftar Menu:", allowed_menu)

        allowed_reply = handle_incoming_wa_message(
            IncomingWAMessage(
                sender_id="6281254941356@s.whatsapp.net",
                chat_id="6281254941356@s.whatsapp.net",
                text="2026001",
                is_group=False,
            ),
            ai_service=main.ai_service,
            safe_mode=False,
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

    def test_export_health_updates_by_date_csv(self) -> None:
        ahmad = self.test_db.get_student_by_nis("2026001")
        budi = self.test_db.get_student_by_nis("2026002")
        self.assertIsNotNone(ahmad)
        self.assertIsNotNone(budi)

        self.test_db.add_health_update(
            student_id=ahmad["id"],
            tanggal="2026-12-01",
            status_kesehatan="Sehat",
            suhu_tubuh="36.5 C",
            keluhan="Tidak ada",
            tindakan_medis="Kontrol rutin",
            catatan_denkes="Catatan tanggal 1 Desember",
            petugas="Serka Dimas",
        )
        self.test_db.add_health_update(
            student_id=budi["id"],
            tanggal="2026-12-02",
            status_kesehatan="Pemulihan",
            suhu_tubuh="37.0 C",
            keluhan="Batuk berkurang",
            tindakan_medis="Vitamin",
            catatan_denkes="Catatan tanggal 2 Desember",
            petugas="Sertu Rina",
        )

        # Filter tepat satu tanggal
        day_resp = self.client.get("/api/health-updates", params={"tanggal": "2026-12-01"})
        self.assertEqual(day_resp.status_code, 200)
        updates = day_resp.json()["updates"]
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["nis_nrp"], "2026001")
        self.assertEqual(updates[0]["catatan_denkes"], "Catatan tanggal 1 Desember")

        # Export CSV satu tanggal (harus punya UTF-8 BOM, header, dan hanya data tanggal itu)
        csv_resp = self.client.get(
            "/api/health-updates/export", params={"tanggal": "2026-12-01"}
        )
        self.assertEqual(csv_resp.status_code, 200)
        self.assertTrue(csv_resp.headers["content-type"].startswith("text/csv"))
        self.assertIn(
            'filename="laporan-denkes-2026-12-01.csv"',
            csv_resp.headers["content-disposition"],
        )
        self.assertTrue(csv_resp.content.startswith(b"\xef\xbb\xbf"))
        csv_text = csv_resp.content.decode("utf-8-sig")
        self.assertIn("Tanggal,NIM/NIS,Nama Siswa", csv_text)
        self.assertIn("Catatan tanggal 1 Desember", csv_text)
        self.assertNotIn("Catatan tanggal 2 Desember", csv_text)

        # Export CSV rentang tanggal menyertakan kedua tanggal
        range_resp = self.client.get(
            "/api/health-updates/export",
            params={"start_date": "2026-12-01", "end_date": "2026-12-02"},
        )
        self.assertEqual(range_resp.status_code, 200)
        self.assertIn(
            'filename="laporan-denkes-2026-12-01_sd_2026-12-02.csv"',
            range_resp.headers["content-disposition"],
        )
        range_text = range_resp.content.decode("utf-8-sig")
        self.assertIn("Catatan tanggal 1 Desember", range_text)
        self.assertIn("Catatan tanggal 2 Desember", range_text)

        # Tanggal invalid mengembalikan HTTP 400
        invalid_resp = self.client.get(
            "/api/health-updates/export", params={"tanggal": "bukan-tanggal"}
        )
        self.assertEqual(invalid_resp.status_code, 400)

    def test_session_ttl_expiration_and_menu_shorthand(self) -> None:
        sender = "ttl-parent"
        fake_now = [100.0]
        with (
            patch.dict(os.environ, {"SESSION_TTL_MINUTES": "1"}),
            patch.object(main.ai_service, "_clock", side_effect=lambda: fake_now[0]),
        ):
            # 1. t=100s -> pesan pertama meminta nama, pesan kedua menampilkan menu awal
            ask_name = self.client.post(
                "/test-chat", json={"sender": sender, "message": "Halo"}
            )
            self.assertEqual(ask_name.status_code, 200)
            self.assertIn("sebutkan *nama bapak/ibu*", ask_name.json()["reply"].lower())

            fake_now[0] = 102.0
            intro = self.client.post(
                "/test-chat", json={"sender": sender, "message": "Ibu Ani"}
            )
            self.assertEqual(intro.status_code, 200)
            self.assertIn("Daftar Menu:", intro.json()["reply"])

            # 2. t=105s -> shorthand menu "1 2026001" langsung menampilkan data siswa instan
            fake_now[0] = 105.0
            shorthand = self.client.post(
                "/test-chat", json={"sender": sender, "message": "1 2026001"}
            )
            self.assertEqual(shorthand.status_code, 200)
            self.assertIn("Ahmad Fauzan", shorthand.json()["reply"])
            self.assertIsNotNone(main.ai_service.get_verified_student_id(sender))

            # 3. t=200s (> 60s sejak aktivitas terakhir t=105s) -> sesi expired, minta nama lagi
            fake_now[0] = 200.0
            expired_resp = self.client.post(
                "/test-chat", json={"sender": sender, "message": "Suhu Ahmad?"}
            )
            self.assertEqual(expired_resp.status_code, 200)
            self.assertIn("sebutkan *nama bapak/ibu*", expired_resp.json()["reply"].lower())

    def test_list_students_with_latest_update_cte(self) -> None:
        # Tambah siswa tanpa update dan siswa dengan beberapa update berbeda tanggal
        no_update_student = self.test_db.add_student(
            nis_nrp="2026005",
            nama="Zaki Ramadhan",
            barak_kamar="Barak E - Kamar 01",
        )
        ahmad = self.test_db.get_student_by_nis("2026001")
        self.assertIsNotNone(ahmad)
        self.test_db.add_health_update(
            student_id=ahmad["id"],
            tanggal="2099-01-02",
            status_kesehatan="Pemulihan",
            catatan_denkes="Update paling baru",
        )

        rows = self.test_db.list_students_with_latest_update()
        by_nis = {r["nis_nrp"]: r for r in rows}

        self.assertIsNone(by_nis[no_update_student["nis_nrp"]]["latest_update"])
        self.assertEqual(by_nis["2026001"]["latest_update"]["tanggal"], "2099-01-02")
        self.assertEqual(
            by_nis["2026001"]["latest_update"]["catatan_denkes"],
            "Update paling baru",
        )

    def test_message_rate_limiter_prevents_pileup_and_stale_backlog(self) -> None:
        mono_now = [1000.0]
        wall_now = [1700000100.0]
        limiter = MessageRateLimiter(
            max_message_age_seconds=60,
            cooldown_seconds=2.0,
            max_messages_per_minute=3,
            clock=lambda: mono_now[0],
            wall_clock=lambda: wall_now[0],
        )
        sender = "628111@s.whatsapp.net"

        # 1. Pesan lama sebelum bot nyala & pesan lebih tua dari 60 detik dianggap stale
        self.assertTrue(limiter.is_stale_message(1700000090))  # 10s sebelum started_at
        self.assertTrue(limiter.is_stale_message(1700000090 * 1000))  # format milidetik
        wall_now[0] = 1700000200.0
        self.assertTrue(limiter.is_stale_message(1700000110))  # umur 90s > 60s
        self.assertFalse(limiter.is_stale_message(1700000198))  # umur 2s -> valid

        # 2. In-flight guard menahan pesan ke-2 selama pesan ke-1 belum selesai
        self.assertEqual(limiter.acquire(sender), (True, None))
        self.assertEqual(limiter.acquire(sender), (False, None))
        limiter.release(sender)

        # 3. Cooldown menahan pesan terlalu cepat (< 2s) dan mengizinkan setelah lewat
        mono_now[0] = 1001.0
        self.assertEqual(limiter.acquire(sender), (False, None))

        mono_now[0] = 1003.0
        self.assertEqual(limiter.acquire(sender), (True, None))
        limiter.release(sender)

        mono_now[0] = 1006.0
        self.assertEqual(limiter.acquire(sender), (True, None))
        limiter.release(sender)

        # 4. Batas per-menit (3 pesan/menit): ke-4 mendapat 1 peringatan sopan, ke-5 diabaikan
        mono_now[0] = 1010.0
        allowed4, notice4 = limiter.acquire(sender)
        self.assertFalse(allowed4)
        self.assertIsNotNone(notice4)
        self.assertIn("terlalu cepat", notice4.lower())

        mono_now[0] = 1015.0
        self.assertEqual(limiter.acquire(sender), (False, None))

        # Setelah 60 detik berlalu dari pesan pertama, kuota pulih kembali
        mono_now[0] = 1065.0
        self.assertEqual(limiter.acquire(sender), (True, None))
        limiter.release(sender)

    def test_resolve_sender_jid_handles_lid(self) -> None:
        import inspect
        from types import SimpleNamespace
        import wa_bot

        lid_jid = SimpleNamespace(User="167980465950908", Server="lid", IsEmpty=False)
        phone_jid = SimpleNamespace(User="6281254941356", Server="s.whatsapp.net", IsEmpty=False)
        empty_jid = SimpleNamespace(User="", Server="", IsEmpty=True)

        wa_bot.clear_lid_cache()

        # Jika Sender @lid dan SenderAlt tersedia, pilih SenderAlt
        src_with_alt = SimpleNamespace(
            Sender=lid_jid, SenderAlt=phone_jid, Chat=lid_jid, IsGroup=False
        )
        self.assertIs(wa_bot.resolve_sender_jid(src_with_alt), phone_jid)

        # Reset cache agar menguji jalur get_pn_from_lid lalu cache hit
        wa_bot.clear_lid_cache()
        mock_wa_client = MagicMock()
        mock_wa_client.get_pn_from_lid.return_value = phone_jid
        src_lid_only = SimpleNamespace(
            Sender=lid_jid, SenderAlt=empty_jid, Chat=lid_jid, IsGroup=False
        )
        self.assertIs(
            wa_bot.resolve_sender_jid(src_lid_only, wa_client=mock_wa_client),
            phone_jid,
        )
        # Pemanggilan kedua untuk LID yang sama memakai cache tanpa memanggil Go FFI lagi
        self.assertIs(
            wa_bot.resolve_sender_jid(src_lid_only, wa_client=mock_wa_client),
            phone_jid,
        )
        mock_wa_client.get_pn_from_lid.assert_called_once_with(lid_jid)

        # Jika Sender biasa (bukan @lid), tetap gunakan Sender
        src_normal = SimpleNamespace(
            Sender=phone_jid, SenderAlt=empty_jid, Chat=phone_jid, IsGroup=False
        )
        self.assertIs(wa_bot.resolve_sender_jid(src_normal), phone_jid)

        # build_whatsapp_client & run_whatsapp_bot menerima shared db & ai_service
        self.assertIn("db", inspect.signature(wa_bot.build_whatsapp_client).parameters)
        self.assertIn("ai_service", inspect.signature(wa_bot.build_whatsapp_client).parameters)
        self.assertIn("db", inspect.signature(wa_bot.run_whatsapp_bot).parameters)
        self.assertIn("ai_service", inspect.signature(wa_bot.run_whatsapp_bot).parameters)

    def test_auto_gender_salutation_detection(self) -> None:
        from ai_service import detect_gender_salutation

        # 1. Deteksi sapaan eksplisit
        self.assertEqual(detect_gender_salutation("Bapak Hendra"), ("male", "Bapak"))
        self.assertEqual(detect_gender_salutation("Pak Agus"), ("male", "Bapak"))
        self.assertEqual(detect_gender_salutation("Ibu Ani"), ("female", "Ibu"))
        self.assertEqual(detect_gender_salutation("Bunda Rina"), ("female", "Ibu"))

        # 2. Deteksi otomatis dari nama tanpa sapaan
        self.assertEqual(detect_gender_salutation("Hendra Wijaya"), ("male", "Bapak"))
        self.assertEqual(detect_gender_salutation("Siti Rahmawati"), ("female", "Ibu"))

        # 3. Nama unisex murni memakai fallback aman Bapak/Ibu, namun kombinasi nama belakang tetap terdeteksi
        self.assertEqual(detect_gender_salutation("Rizky"), ("unknown", "Bapak/Ibu"))
        self.assertEqual(detect_gender_salutation("Dwi"), ("unknown", "Bapak/Ibu"))
        self.assertEqual(detect_gender_salutation("Dwi Putri"), ("female", "Ibu"))
        self.assertEqual(detect_gender_salutation("Dwi Putra"), ("male", "Bapak"))

        # 4. Pengirim pria tanpa sapaan -> sapaan "Bapak" diterapkan otomatis
        male_menu = self._onboard("gender-male", name="Agus Pratama")
        self.assertIn("Terima kasih, *Bapak Agus Pratama*", male_menu["reply"])
        self.assertIn("keperluan Bapak.", male_menu["reply"])
        self.assertEqual(main.ai_service.get_parent_salutation("gender-male"), "Bapak")

        male_opt2 = self.client.post(
            "/test-chat", json={"sender": "gender-male", "message": "2"}
        )
        self.assertEqual(male_opt2.status_code, 200)
        self.assertIn("pertanyaan Bapak", male_opt2.json()["reply"])

        # 5. Pengirim wanita tanpa sapaan -> sapaan "Ibu" diterapkan otomatis
        female_menu = self._onboard("gender-female", name="Siti Rahmawati")
        self.assertIn("Terima kasih, *Ibu Siti Rahmawati*", female_menu["reply"])
        self.assertIn("keperluan Ibu.", female_menu["reply"])
        self.assertEqual(main.ai_service.get_parent_salutation("gender-female"), "Ibu")

        female_exit = self.client.post(
            "/test-chat", json={"sender": "gender-female", "message": "/keluar"}
        )
        self.assertEqual(female_exit.status_code, 200)
        self.assertIn("kapan pun Ibu ingin", female_exit.json()["reply"])

        # 6. Pengirim nama unisex -> fallback aman "Bapak/Ibu"
        unisex_menu = self._onboard("gender-unisex", name="Rizky")
        self.assertIn("Terima kasih, *Rizky*", unisex_menu["reply"])
        self.assertIn("keperluan Bapak/Ibu.", unisex_menu["reply"])
        self.assertEqual(main.ai_service.get_parent_salutation("gender-unisex"), "Bapak/Ibu")

        # 7. Nama huruf kecil ("Nama saya wawan") otomatis dirapikan jadi "Bapak Wawan" dan tidak auto-link siswa
        lower_menu = self._onboard("gender-lower-male", name="Nama saya wawan")
        self.assertIn("Terima kasih, *Bapak Wawan*", lower_menu["reply"])
        self.assertEqual(main.ai_service.get_parent_salutation("gender-lower-male"), "Bapak")
        self.assertIsNone(main.ai_service.get_verified_student_id("gender-lower-male"))

    def test_outbound_throttle_health_cache_and_429_retry(self) -> None:
        from whatsapp_service import OutboundReplyThrottle, compute_human_typing_delay

        # 1. OutboundReplyThrottle memberi jeda berjenjang pada panggilan bersamaan (tanpa & dengan jitter)
        sleep_calls: list[float] = []
        throttle = OutboundReplyThrottle(
            min_interval_seconds=1.2,
            jitter_seconds=0.0,
            clock=lambda: 100.0,
            sleep=lambda sec: sleep_calls.append(round(sec, 3)),
        )
        self.assertAlmostEqual(throttle.wait(), 0.0)
        self.assertAlmostEqual(throttle.wait(), 1.2)
        self.assertAlmostEqual(throttle.wait(), 2.4)
        self.assertEqual(sleep_calls, [1.2, 2.4])

        jitter_sleeps: list[float] = []
        jitter_throttle = OutboundReplyThrottle(
            min_interval_seconds=1.2,
            jitter_seconds=0.8,
            clock=lambda: 100.0,
            sleep=lambda sec: jitter_sleeps.append(round(sec, 3)),
            jitter_fn=lambda _lo, hi: hi * 0.5,
        )
        self.assertAlmostEqual(jitter_throttle.wait(), 0.0)
        self.assertAlmostEqual(jitter_throttle.wait(), 1.6)
        self.assertEqual(jitter_sleeps, [1.6])

        # Simulasi mengetik manusia proporsional dengan panjang teks
        short_delay = compute_human_typing_delay("Halo", jitter_fn=lambda _a, _b: 0.0)
        long_delay = compute_human_typing_delay("A" * 200, jitter_fn=lambda _a, _b: 0.0)
        self.assertGreaterEqual(short_delay, 0.6)
        self.assertLessEqual(long_delay, 1.8)
        self.assertGreater(long_delay, short_delay)

        # 2. Cache FAQ kesehatan: sapaan sama memakai cache (1x Gemini), sapaan beda memicu panggilan baru
        mock_response = MagicMock()
        mock_response.text = "Untuk demam ringan, perbanyak minum air putih dan istirahat."
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response

        self._onboard("faq-ibu-1", name="Ibu Ani")
        self._onboard("faq-ibu-2", name="Ibu Dewi")
        self._onboard("faq-bapak-1", name="Bapak Hendra")

        with (
            patch.dict(
                os.environ,
                {"GEMINI_API_KEY": "real-test-key", "HEALTH_CACHE_TTL_SECONDS": "600"},
            ),
            patch.object(main.ai_service, "_get_client", return_value=mock_client),
        ):
            r1 = self.client.post(
                "/test-chat",
                json={"sender": "faq-ibu-1", "message": "Cara meredakan demam ringan?"},
            )
            r2 = self.client.post(
                "/test-chat",
                json={"sender": "faq-ibu-2", "message": "cara   meredakan demam ringan"},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r1.json()["reply"], r2.json()["reply"])
            self.assertEqual(mock_client.models.generate_content.call_count, 1)

            r3 = self.client.post(
                "/test-chat",
                json={"sender": "faq-bapak-1", "message": "Cara meredakan demam ringan?"},
            )
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(mock_client.models.generate_content.call_count, 2)

        # 3. Retry 429 RESOURCE_EXHAUSTED: gagal pertama -> sleep 1.5s -> sukses kedua
        mock_retry_response = MagicMock()
        mock_retry_response.text = "Perbanyak cairan dan kompres hangat."
        mock_retry_client = MagicMock()
        mock_retry_client.models.generate_content.side_effect = [
            Exception("429 RESOURCE_EXHAUSTED"),
            mock_retry_response,
        ]
        retry_sleeps: list[float] = []
        self._onboard("retry-429-parent", name="Ibu Siti")
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "real-test-key"}),
            patch.object(main.ai_service, "_get_client", return_value=mock_retry_client),
            patch.object(
                main.ai_service,
                "_sleep",
                side_effect=lambda sec: retry_sleeps.append(sec),
            ),
        ):
            retry_resp = self.client.post(
                "/test-chat",
                json={"sender": "retry-429-parent", "message": "Bagaimana menangani batuk kering?"},
            )
            self.assertEqual(retry_resp.status_code, 200)
            self.assertIn("kompres hangat", retry_resp.json()["reply"])
            self.assertEqual(mock_retry_client.models.generate_content.call_count, 2)
            self.assertEqual(retry_sleeps, [1.5])

    def test_delete_student_and_health_update_endpoints(self) -> None:
        # 1. Tambah siswa baru beserta 2 catatan pemeriksaan
        s_resp = self.client.post(
            "/api/students",
            json={
                "nis_nrp": "2026099",
                "nama": "Siswa Hapus",
                "barak_kamar": "Barak Z - 01",
            },
        )
        self.assertEqual(s_resp.status_code, 201)
        student_id = s_resp.json()["id"]

        u1 = self.client.post(
            "/api/health-updates",
            json={
                "student_id": student_id,
                "tanggal": "2026-12-10",
                "status_kesehatan": "Sehat",
                "catatan_denkes": "Catatan Pertama",
            },
        )
        u2 = self.client.post(
            "/api/health-updates",
            json={
                "student_id": student_id,
                "tanggal": "2026-12-11",
                "status_kesehatan": "Pemulihan",
                "catatan_denkes": "Catatan Kedua",
            },
        )
        self.assertEqual(u1.status_code, 201)
        self.assertEqual(u2.status_code, 201)
        u1_id = u1.json()["id"]
        u2_id = u2.json()["id"]

        # 2. Hapus catatan pemeriksaan pertama via DELETE /api/health-updates/{id}
        del_u1 = self.client.delete(f"/api/health-updates/{u1_id}")
        self.assertEqual(del_u1.status_code, 200)
        self.assertEqual(del_u1.json()["status"], "deleted")
        remaining_history = self.test_db.get_student_health_history(student_id)
        self.assertEqual([h["id"] for h in remaining_history], [u2_id])
        self.assertEqual(self.client.delete(f"/api/health-updates/{u1_id}").status_code, 404)

        # 3. Hapus siswa via DELETE /api/students/{id} -> siswa dan catatan tersisa ikut terhapus
        del_student = self.client.delete(f"/api/students/{student_id}")
        self.assertEqual(del_student.status_code, 200)
        self.assertEqual(del_student.json()["status"], "deleted")
        self.assertIsNone(self.test_db.get_student_by_id(student_id))
        self.assertEqual(self.test_db.get_student_health_history(student_id), [])
        self.assertEqual(self.client.delete(f"/api/students/{student_id}").status_code, 404)

        # 4. Portal /denkes memuat tombol dan handler hapus data
        portal_html = self.client.get("/denkes").text
        self.assertIn("data-delete-student-id", portal_html)
        self.assertIn("data-delete-update-id", portal_html)


if __name__ == "__main__":
    unittest.main()
