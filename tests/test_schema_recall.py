from evaluation.schema_recall import columns_read


def test_columns_read_sees_through_aliases_and_subqueries(database):
    sql = (
        "SELECT T1.NAME FROM item AS T1 WHERE T1.id = (SELECT MAX(id) FROM item) AND 'price' = 'x'"
    )
    assert columns_read(database, sql) == {("item", "name"), ("item", "id")}
    assert columns_read(database, "SELECT * FROM item") == {
        ("item", "id"),
        ("item", "name"),
        ("item", "price"),
    }
