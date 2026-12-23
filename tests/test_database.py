from src.database import Database


def test_manual_description_edit_flag_persists(tmp_path):
    database=Database(tmp_path/"rfq.db")
    rfq_id=database.save_rfq(
        "requirements.pdf",
        1,
        0.1,
        [{"page_number":1,"text":"customer source"}],
        [{"item_number":"1","description":"Original desc","original_text":"Original desc","quantity":1,"customer_fields":{"P&ID":"P-101"}}],
    )
    item=database.get_items(rfq_id)[0]
    item["description"]="Engineer-corrected description"
    item["manually_edited"]=True
    database.update_item(item)

    updated=database.get_items(rfq_id)[0]
    assert updated["description"]=="Engineer-corrected description"
    assert bool(updated["manually_edited"]) is True
    assert updated["customer_fields"]=={"P&ID":"P-101"}
