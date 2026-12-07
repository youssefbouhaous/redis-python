import socket
import sys
import threading
import time
import argparse

d = {}
lock = threading.Lock()


class Steam:
    def __init__(self, ti, seq, data) -> None:
        self.id = str(ti) + "-" + str(seq)
        self.data = {}
        self.ti = ti
        self.seq = seq
        for i in range(0, len(data), 2):
            if not self.id in self.data:
                self.data[self.id] = []
            self.data[self.id].append((data[i], data[i + 1]))

    def add(self, data, ti, seq):
        self.seq = seq
        self.ti = ti
        self.id = str(ti) + "-" + str(seq)
        for i in range(0, len(data), 2):
            if not self.id in self.data:
                self.data[self.id] = []
            self.data[self.id].append((data[i], data[i + 1]))


class Client:
    def __init__(self) -> None:
        self.multiCalled = False
        self.queue = []
        self.watch = {}
        self.replicaof = None
        self.client_s = None


def cmds(client_s, lines, command, clientM: Client):
    if command.startswith("EXEC"):
        if clientM.multiCalled:
            client_s.sendall(f"*{len(clientM.queue)}\r\n".encode())
            clientM.multiCalled = False
        else:
            client_s.sendall("-ERR EXEC without MULTI\r\n".encode())
    elif command == "DISCARD":
        if clientM.multiCalled:
            clientM.queue = []
            clientM.watch = {}
            client_s.sendall("+OK\r\n".encode())
            clientM.multiCalled = False
        else:
            client_s.sendall("-ERR DISCARD without MULTI\r\n".encode())
    elif command == "WATCH":
        if clientM.multiCalled:
            client_s.sendall(b"-ERR WATCH inside MULTI is not allowed\r\n")
        else:
            keys = lines[4::2]
            for key in keys:
                if not key in d:
                    clientM.watch[key] = ()
                else:
                    clientM.watch[key] = d[key]
            client_s.sendall("+OK\r\n".encode())
    elif command == "UNWATCH":
        clientM.watch = {}
        client_s.sendall("+OK\r\n".encode())
    elif clientM.multiCalled:
        print("we should be here")
        client_s.sendall("+QUEUED\r\n".encode())
    elif command.startswith("MULTI"):
        clientM.multiCalled = True
        client_s.sendall("+OK\r\n".encode())

    elif command.startswith("PING"):
        client_s.sendall(b"+PONG\r\n")
    elif command.startswith("ECHO"):
        msg = "$" + str(len(lines[4])) + "\r\n" + lines[4] + "\r\n"
        client_s.sendall(msg.encode())
    elif command.startswith("SET"):
        with lock:
            t = 0
            if len(lines) > 8:
                if lines[8] == "EX":
                    t += float(lines[10])
                elif lines[8] == "PX":
                    t += float(lines[10]) / 1000
                d[lines[4]] = (lines[6], t + time.time())
            else:
                d[lines[4]] = (lines[6], None)
            client_s.sendall(b"+OK\r\n")
    elif command.startswith("RPUSH"):
        with lock:
            if not lines[4] in d:
                d[lines[4]] = []
            for i in range(6, len(lines), 2):
                d[lines[4]].append(lines[i])
            msg: str = ":" + str(len(d[lines[4]])) + "\r\n"
            client_s.sendall(msg.encode())
    elif command.startswith("LPUSH"):
        with lock:
            if not lines[4] in d:
                d[lines[4]] = []
            for i in range(6, len(lines), 2):
                d[lines[4]].insert(0, lines[i])
            msg: str = ":" + str(len(d[lines[4]])) + "\r\n"
            client_s.sendall(msg.encode())
    elif command.startswith("LLEN"):
        w = lines[4]
        if not w in d:
            client_s.sendall(":0\r\n".encode())
        else:
            client_s.sendall(f":{len(d[w])}\r\n".encode())
    elif command.startswith("LPOP"):
        with lock:
            if not lines[4] in d or len(d[lines[4]]) == 0:
                client_s.sendall("$-1\r\n".encode())
            else:
                if len(lines) > 6:
                    topop = int(lines[6])
                    client_s.sendall(f"*{min(len(lines[4]), topop)}\r\n".encode())
                    while topop > 0 and len(d[lines[4]]) > 0:
                        x = d[lines[4]].pop(0)
                        msg: str = "$" + str(len(x)) + "\r\n" + x + "\r\n"
                        client_s.sendall(msg.encode())
                        topop -= 1
                else:
                    x = d[lines[4]].pop(0)
                    msg: str = "$" + str(len(x)) + "\r\n" + x + "\r\n"
                    client_s.sendall(msg.encode())
    elif command.startswith("BLPOP"):
        w = lines[4]
        t = float(lines[6])
        le = 0
        p = None
        if t == 0:
            while True:
                with lock:
                    if w in d and len(d[w]) > 0:
                        le = len(d[w])
                        p = d[w].pop(0)
                        break
                time.sleep(0.01)
        else:
            t += time.time()
            while True:
                with lock:
                    if w in d and len(d[w]) > 0:
                        le = len(d[w])
                        p = d[w].pop(0)
                    elif t < time.time():
                        break
                time.sleep(0.01)
        if le == 0:
            client_s.sendall("*-1\r\n".encode())
        else:
            client_s.sendall(f"*{le + 1}\r\n".encode())
            client_s.sendall(f"${len(w)}\r\n{w}\r\n".encode())

            client_s.sendall(f"${len(p)}\r\n{p}\r\n".encode())
    elif command.startswith("TYPE"):
        w = lines[4]
        if not w in d:
            client_s.sendall("+none\r\n".encode())
        else:
            w = d[w]
            if type(w) == Steam:
                client_s.sendall("+stream\r\n".encode())
            elif type(w[0]) == str:
                client_s.sendall("+string\r\n".encode())

    elif command.startswith("LRANGE"):
        w = lines[4]
        if not w in d:
            client_s.sendall("*0\r\n".encode())
        else:
            n = len(d[w])
            l = int(lines[6])
            r = int(lines[8])
            if l < 0:
                l = max(n + l, 0)
            if r < 0:
                r = max(r + n, 0)
            client_s.sendall(f"*{len(d[w][l : r + 1])}\r\n".encode())
            for x in d[w][l : r + 1]:
                msg = f"${len(x)}\r\n" + x + "\r\n"
                client_s.sendall(msg.encode())
    elif command.startswith("GET"):
        if not lines[4] in d:
            client_s.sendall("$-1\r\n".encode())
        else:
            x = d[lines[4]]
            if (not x[1] is None) and x[1] < time.time():
                client_s.sendall("$-1\r\n".encode())
            else:
                msg = x[0]
                msg: str = "$" + str(len(msg)) + "\r\n" + msg + "\r\n"
                client_s.sendall(msg.encode())
    elif command.startswith("XRANGE"):
        key = lines[4]
        l = lines[6]
        r = lines[8]

        if not key in d:
            client_s.sendall("$-1\r\n".encode())
        else:
            s: Steam = d[key]
            if r == "+":
                r = s.id
            data = s.data
            output = []
            for x in data:
                if l <= x <= r:
                    output.append((x, data[x]))
            client_s.sendall(f"*{len(output)}\r\n".encode())
            for x in output:
                len_x = len(x[1])
                client_s.sendall(f"*2\r\n${len(x[0])}\r\n{x[0]}\r\n".encode())
                client_s.sendall(f"*{len_x * 2}\r\n".encode())
                for y in x[1]:
                    k = y[0]
                    v = y[1]
                    client_s.sendall(f"${len(k)}\r\n{k}\r\n".encode())
                    client_s.sendall(f"${len(v)}\r\n{v}\r\n".encode())
    elif command.startswith("XREAD"):
        if lines[4].upper() == "BLOCK":
            t = -1
            if lines[6] != "0":
                t = int(lines[6]) + time.time() * 1000
            key = lines[10]
            kid = lines[12]
            found = False
            if kid == "$":
                kid = d[key].id
            while True and not found:
                with lock:
                    if t != -1 and t <= time.time() * 1000:
                        break
                    if key in d and type(d[key]) == Steam:
                        for y in d[key].data:
                            if y > kid:
                                found = True
                                break
                time.sleep(0.01)
            if not found:
                client_s.sendall("*-1\r\n".encode())
            else:
                client_s.sendall("*1\r\n*2\r\n".encode())
                client_s.sendall(f"${len(key)}\r\n{key}\r\n".encode())
                client_s.sendall("*1\r\n*2\r\n".encode())
                for y in d[key].data:
                    if y > kid:
                        x = d[key].data[y][0]
                        client_s.sendall(f"${len(y)}\r\n{y}\r\n".encode())
                        client_s.sendall("*2\r\n".encode())
                        client_s.sendall(f"${len(x[0])}\r\n{x[0]}\r\n".encode())
                        client_s.sendall(f"${len(x[1])}\r\n{x[1]}\r\n".encode())
                        break
        else:
            n = len(lines)
            arr = lines[6:n:2]
            keys = []
            ls = []
            for x in arr:
                if x.isalpha():
                    keys.append(x)
                else:
                    ls.append(x)
            if len(keys) > 1:
                client_s.sendall(f"*{len(keys)}\r\n".encode())
            else:
                client_s.sendall(f"*1\r\n".encode())
            for i in range(len(keys)):
                key = keys[i]
                l = ls[i]
                if not key in d:
                    client_s.sendall("$-1\r\n".encode())
                else:
                    s: Steam = d[key]
                    data = s.data
                    output = []
                    for x in data:
                        if l < x:
                            output.append((x, data[x]))
                    client_s.sendall(f"*2\r\n".encode())
                    client_s.sendall(f"${len(key)}\r\n{key}\r\n".encode())
                    client_s.sendall(f"*{len(output)}\r\n".encode())
                    for x in output:
                        len_x = len(x[1])
                        client_s.sendall(f"*2\r\n${len(x[0])}\r\n{x[0]}\r\n".encode())
                        client_s.sendall(f"*{len_x * 2}\r\n".encode())
                        for y in x[1]:
                            k = y[0]
                            v = y[1]
                            client_s.sendall(f"${len(k)}\r\n{k}\r\n".encode())
                            client_s.sendall(f"${len(v)}\r\n{v}\r\n".encode())
    elif command.startswith("INCR"):
        key = lines[4]
        if key not in d or d[key][0].isdigit():
            if key not in d:
                d[key] = ("0", None)
            val = d[key]
            d[key] = (str(int(val[0]) + 1), val[1])
            client_s.sendall(f":{d[key][0]}\r\n".encode())
        else:
            client_s.sendall(
                "-ERR value is not an integer or out of range\r\n".encode()
            )
    elif command.startswith("INFO"):
        role = "role:" + ("master" if clientM.replicaof is None else "slave")
        master_replid = "master_replid:" + "8371b4fb1155b71f4a04d3e1bc3e18c4a990aeeb"
        master_repl_offset = "master_repl_offset:" + "0"
        response = role + "\r\n" + master_replid + "\r\n" + master_repl_offset
        client_s.sendall(f"${len(response)}\r\n{response}\r\n".encode())
    elif command.startswith("REPLCONF"):
        client_s.sendall("+OK\r\n".encode())
    elif command.startswith("PSYNC"):
        client_s.sendall(f"+FULLRESYNC 8371b4fb1155b71f4a04d3e1bc3e18c4a990aeeb 0\r\n".encode())
        rdb = bytes.fromhex("524544495330303131fa0972656469732d76657205372e322e30fa0a72656469732d62697473c040fa056374696d65c26d08bc65fa08757365642d6d656dc2b0c41000fa08616f662d62617365c000fff06e3bfec0ff5aa2")
        client_s.sendall(f"${len(rdb)}\r\n".encode()+rdb)
    elif command.startswith("XADD"):
        with lock:
            key = lines[4]
            id = lines[6]
            if id == "*":
                seq = 0
                ti = round(time.time() * 1000)
            else:
                ti, seq = id.split("-")
                ti = int(ti)
            if ti == 0 and seq == "0":
                client_s.sendall(
                    "-ERR The ID specified in XADD must be greater than 0-0\r\n".encode()
                )
                return
            n = len(lines)
            data = []
            for i in range(8, n, 2):
                data.append(lines[i])
            if not key in d:
                if seq == "*":
                    if ti == 0:
                        seq = 1
                    elif ti > 0:
                        seq = 0
                d[key] = Steam(ti=ti, seq=seq, data=data)
            else:
                s: Steam = d[key]
                if seq == "*":
                    if s.ti < ti:
                        seq = 0
                    else:
                        seq = s.seq + 1
                if ti < s.ti or (ti == s.ti and seq <= s.seq):
                    client_s.sendall(
                        "-ERR The ID specified in XADD is equal or smaller than the target stream top item\r\n".encode()
                    )
                    return
                s.add(data=data, ti=ti, seq=seq)
            s: Steam = d[key]
            id = s.id
            client_s.sendall(f"${len(id)}\r\n{id}\r\n".encode())


def handler(clientM: Client):
    client_s =clientM.client_s
    while True:
        data = client_s.recv(1024)
        if not data:
            return
        line: str = data.decode("utf-8")
        lines = line.split("\r\n")
        command = lines[2].upper()
        if clientM.multiCalled:
            if command != "EXEC":
                clientM.queue.append((lines, command))
                cmds(client_s, lines, command, clientM)
            else:
                invalid = False
                for kw in clientM.watch:
                    if (kw in d) and clientM.watch[kw] != d[kw]:
                        invalid = True
                        clientM.queue = []
                        clientM.watch = {}
                        break

                if invalid:
                    clientM.multiCalled = False
                    client_s.sendall("*-1\r\n".encode())
                else:
                    cmds(client_s, lines, command, clientM)
                    if not clientM.multiCalled:
                        for l, c in clientM.queue:
                            cmds(client_s, l, c, clientM)
                        clientM.queue = []

        else:
            cmds(client_s, lines, command, clientM)

def sendasync(master_socket, args):
    master_socket.sendall(b"*1\r\n$4\r\nPING\r\n")
    master_socket.recv(1024)
    master_socket.sendall(f"*3\r\n$8\r\nREPLCONF\r\n$14\r\nlistening-port\r\n${len(str(args.port))}\r\n{args.port}\r\n".encode())
    master_socket.recv(1024)
    master_socket.sendall("*3\r\n$8\r\nREPLCONF\r\n$4\r\ncapa\r\n$6\r\npsync2\r\n".encode())
    master_socket.recv(1024)
    master_socket.sendall(b"*3\r\n$5\r\nPSYNC\r\n$1\r\n?\r\n$2\r\n-1\r\n")
    master_socket.recv(1024)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=6379)
    parser.add_argument("--replicaof", type=str, default=None)
    args = parser.parse_args()
    server_socket = socket.create_server(("localhost", args.port), reuse_port=True)
    if not args.replicaof is None:
        master_host, master_port = args.replicaof.split()
        master_port = int(master_port)
        master_socket = socket.create_connection((master_host, master_port))
        sendasync(master_socket, args)
    while True:
        client_s, client_a = server_socket.accept()
        clientM = Client()
        clientM.client_s = client_s
        clientM.replicaof = args.replicaof
        threading.Thread(target=handler, args=(clientM,)).start()


if __name__ == "__main__":
    main()
