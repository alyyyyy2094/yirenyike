"""仅在专用私网提供固定目的地的 HTTPS 隧道，模型密钥和报文由两端加密。"""
import asyncio
import ipaddress
import os

DESTINATION = ("api.deepseek.com", 443)


async def copy_stream(source, destination):
    while chunk := await asyncio.wait_for(source.read(65536), timeout=90):
        destination.write(chunk)
        await asyncio.wait_for(destination.drain(), timeout=15)


async def connect(reader, writer):
    peer = writer.get_extra_info("peername")
    upstream = None
    streams = []
    try:
        if not peer or ipaddress.ip_address(peer[0]) not in ipaddress.ip_network(os.environ["RELAY_SOURCE"]):
            return
        request = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
        if request.split(b"\r\n", 1)[0] != b"CONNECT api.deepseek.com:443 HTTP/1.1":
            writer.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
            await writer.drain()
            return
        remote, upstream = await asyncio.wait_for(asyncio.open_connection(*DESTINATION), timeout=5)
        writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        await writer.drain()
        streams = [asyncio.create_task(copy_stream(reader, upstream)),
                   asyncio.create_task(copy_stream(remote, writer))]
        await asyncio.wait(streams, return_when=asyncio.FIRST_COMPLETED)
    except (TimeoutError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        pass
    finally:
        for task in streams:
            task.cancel()
        await asyncio.gather(*streams, return_exceptions=True)
        if upstream:
            upstream.close()
        writer.close()


async def main():
    server = await asyncio.start_server(connect, "0.0.0.0", 18504, limit=8192)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
