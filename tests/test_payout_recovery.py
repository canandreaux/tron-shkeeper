from unittest.mock import MagicMock
from decimal import Decimal
import json

import pytest
from requests import HTTPError
from app.api import payout
from app import wallet


def test_journal_before_broadcast_and_read_only_recovery(monkeypatch):
    source = object.__new__(wallet.Wallet)
    source.symbol = "TRX"
    source.main_account = {"public": "from", "private": "stub"}
    source.client = MagicMock()
    builder = source.client.trx.transfer.return_value
    builder._raw_data = {"expiration": 0}
    signed = builder.build.return_value.sign.return_value
    signed.txid = "original"
    monkeypatch.setattr(wallet.wallet_encryption, "decrypt", lambda _: "00")
    monkeypatch.setattr(wallet, "PrivateKey", MagicMock())
    journal = {}
    def insert(sql, params):
        signed.broadcast.assert_not_called()
        journal[params[0]] = json.loads(params[1])
    monkeypatch.setattr(wallet, "query_db2", insert)
    signed.broadcast.return_value.wait.side_effect = HTTPError("429")
    with pytest.raises(HTTPError):
        source.transfer("to", Decimal("1"), journal_key="key")
    client = source.client
    monkeypatch.setattr(payout.ConnectionManager, "client", lambda: client)
    client.get_solid_transaction_info.side_effect = [
        HTTPError("429"), {}, {"id": "original", "blockNumber": 1, "contractResult": [""]},
    ]
    for expected in ["RECONCILING", "RECONCILING", "SUCCESS"]:
        response = payout.recover_payouts([journal["key"]], "TRX")
        assert response["status"] == expected
    assert response["result"][0]["txids"] == ["original"]
    signed.broadcast.assert_called_once()


@pytest.mark.parametrize("result, expected", [("SUCCESS", "success"), ("REVERT", "error")])
def test_token_receipt(monkeypatch, result, expected):
    client = MagicMock()
    monkeypatch.setattr(payout.ConnectionManager, "client", lambda: client)
    client.get_solid_transaction_info.return_value = {
        "id": "original", "blockNumber": 1, "receipt": {"result": result},
    }
    response = payout.recover_payouts([{"txids": ["original"]}], "USDT")
    assert response["result"][0]["status"] == expected
