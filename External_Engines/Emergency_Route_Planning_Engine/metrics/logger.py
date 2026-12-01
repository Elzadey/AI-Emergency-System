import time


class MetricsLogger:
    def __init__(self):
        self.runs = []
        self.current = None

    def start_run(self, algo_name, map_name):
        self.current = {
            "algorithm": algo_name,
            "map": map_name,
            "start_time": time.time(),
            "total_nodes_explored": 0,
            "total_replans": 0,
            "path_lengths": [],
        }

    def record_planning(self, nodes_explored, path_length):
        if self.current is None:
            return
        self.current["total_nodes_explored"] += nodes_explored
        if path_length > 0:
            self.current["path_lengths"].append(path_length)
            self.current["total_replans"] += 1

    def end_run(self, env_stats):
        if self.current is None:
            return
        self.current["duration"] = time.time() - self.current["start_time"]
        self.current.update(env_stats)
        lengths = self.current["path_lengths"]
        self.current["avg_path_length"] = sum(lengths) / len(lengths) if lengths else 0
        self.runs.append(self.current)
        self.current = None
