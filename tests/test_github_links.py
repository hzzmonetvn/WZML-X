import asyncio
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1] / "bot/helper"
DOWNLOADS = ROOT / "mirror_leech_utils/download_utils"
RELEASE = "https://github.com/example/project/releases/download/v1/file.zip"


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


links = load("github_links", ROOT / "ext_utils/github_links.py")


class GithubLinksTest(unittest.TestCase):
    def test_artifact_routes(self):
        for path in (
            "actions/artifacts/42",
            "actions/runs/12/artifacts/42",
            "suites/10/artifacts/42",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    links.github_actions_link(f"https://github.com/example/project/{path}"),
                    ("https://nightly.link/example/project/actions/artifacts/42.zip", True),
                )

    def test_run_is_not_a_file(self):
        run = "https://github.com/example/project/actions/runs/12/"
        self.assertEqual(
            links.github_actions_link(run),
            ("https://nightly.link/example/project/actions/runs/12", False),
        )
        self.assertFalse(links.is_proxy_eligible(run))

    def test_common_download_routes(self):
        for url in (
            RELEASE,
            "https://github.com/example/project/releases/latest/download/file.zip",
            "https://github.com/example/project/archive/refs/heads/main.zip",
            "https://github.com/example/project/raw/main/file.txt",
            "https://raw.githubusercontent.com/example/project/main/file.txt",
        ):
            self.assertTrue(links.is_proxy_eligible(url), url)

    def test_proxy_does_not_receive_sensitive_or_unrelated_urls(self):
        for url in (
            RELEASE + "?token=test",
            RELEASE + "#secret",
            RELEASE.replace("github.com", "account:secret@github.com"),
            RELEASE.replace("github.com", "github.com.example.net"),
            "https://github.com/example/project",
            "https://github.com/example/project/releases/tag/v1",
        ):
            self.assertFalse(links.is_proxy_eligible(url), url)


class GithubPickerTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.chat = SimpleNamespace(id=15)
        self.prompt = type("Message", (), {})()
        self.prompt.chat = self.chat
        self.listener = SimpleNamespace(user_id=7, message=SimpleNamespace(chat=self.chat))
        self.send = AsyncMock(return_value=self.prompt)
        self.delete = AsyncMock()
        markup = Mock()
        package = "_gh_test.helper.telegram_helper"
        types = ModuleType("pyrogram.types")
        types.Message = type(self.prompt)
        buttons = ModuleType(f"{package}.button_build")
        buttons.ButtonMaker = lambda: markup
        messages = ModuleType(f"{package}.message_utils")
        messages.send_message, messages.delete_message = self.send, self.delete
        with patch.dict(sys.modules, {
            types.__name__: types,
            buttons.__name__: buttons,
            messages.__name__: messages,
        }):
            self.picker = load(
                "_gh_test.helper.mirror_leech_utils.download_utils.github_select",
                DOWNLOADS / "github_select.py",
            )
        self.markup = markup

    async def test_owner_choice(self):
        pending = asyncio.create_task(self.picker.pick_github_url(self.listener, RELEASE))
        await asyncio.sleep(0)
        self.assertFalse(pending.done())
        token, = self.picker._pending
        query = SimpleNamespace(
            data=f"ghpick {token} 1", from_user=SimpleNamespace(id=8),
            message=self.prompt, answer=AsyncMock(),
        )
        await self.picker.github_proxy_choice(None, query)
        self.assertFalse(self.picker._pending[token][2].done())
        query.from_user.id = 7
        await self.picker.github_proxy_choice(None, query)
        self.assertEqual(await pending, f"https://gh-proxy.com/{RELEASE}")
        self.assertEqual(self.markup.data_button.call_count, 22)
        self.assertFalse(self.picker._pending)
        self.delete.assert_awaited_once_with(self.prompt)

    async def test_direct_on_timeout_or_send_failure(self):
        self.picker.GITHUB_WAIT_SECONDS = 0
        self.assertEqual(await self.picker.pick_github_url(self.listener, RELEASE), RELEASE)
        self.send.return_value = "Could not send"
        self.assertEqual(await self.picker.pick_github_url(self.listener, RELEASE), RELEASE)
        self.assertFalse(self.picker._pending)
