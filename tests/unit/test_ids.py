from struturaai.shared.ids import id_timestamp_ms, new_id


def test_ids_unicos_e_ordenaveis():
    ids = [new_id() for _ in range(5000)]
    assert len(set(ids)) == len(ids)
    assert ids == sorted(ids)
    assert all(len(i) == 26 for i in ids)


def test_timestamp_recuperavel():
    import time

    before = int(time.time() * 1000)
    i = new_id()
    assert abs(id_timestamp_ms(i) - before) < 1000
