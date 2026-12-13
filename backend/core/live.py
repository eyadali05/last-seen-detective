clients=set()
async def broadcast(case_id):
    for ws in list(clients):
        try: await ws.send_json({'type':'CASE_UPDATED','case_id':case_id})
        except Exception: clients.discard(ws)
