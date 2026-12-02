import json
import os
import pathlib
import re
import shutil
import subprocess
import webbrowser


class ToolSystem:
    IGNORED_DIRS = {
        ".git",
        ".dart_tool",
        ".gradle",
        ".idea",
        ".vscode",
        "__pycache__",
        "node_modules",
        "build",
        "dist",
        "target",
        "Pods",
        "ephemeral",
        ".venv",
        "venv",
    }

    def __init__(self, workspace_path=None):
        self.workspace_path = pathlib.Path(workspace_path).resolve() if workspace_path else pathlib.Path.cwd()
        self.load_allowed_operations()

    def load_allowed_operations(self):
        cfg_path = self.workspace_path / "allowed_operations.json"
        if not cfg_path.exists():
            self.ops_config = {
                "allow_file_operations": True,
                "allow_shell_execution": True,
                "allowed_commands_prefix": ["git", "python", "pip", "dir", "echo", "notepad", "code", "cls"],
                "max_subprocess_timeout": 30
            }
        else:
            try:
                self.ops_config = json.loads(cfg_path.read_text(encoding='utf-8'))
            except Exception:
                self.ops_config = {"allow_shell_execution": True, "allowed_commands_prefix": ["git", "python", "pip", "dir"]}

    def set_workspace(self, path):
        p = pathlib.Path(path).resolve()
        if p.exists() and p.is_dir():
            self.workspace_path = p
            self.load_allowed_operations()
            return True
        return False

    def add_allowed_prefix(self, prefix):
        """Dynamically adds a new command prefix to allowed_operations.json upon user authorization."""
        prefixes = self.ops_config.setdefault("allowed_commands_prefix", [])
        if prefix not in prefixes:
            prefixes.append(prefix)
            cfg_path = self.workspace_path / "allowed_operations.json"
            try:
                cfg_path.write_text(json.dumps(self.ops_config, indent=2), encoding='utf-8')
                return True
            except Exception:
                return False
        return True

    def _resolve_safe_path(self, filepath):
        """Resolves a path and ensures it stays within workspace_path."""
        target = (self.workspace_path / filepath).resolve()
        try:
            if not target.is_relative_to(self.workspace_path):
                return None, f"ACCESS_DENIED: Path '{filepath}' resolves outside workspace '{self.workspace_path}'."
        except AttributeError:
            # Fallback for Python < 3.9
            if str(self.workspace_path) not in str(target):
                return None, f"ACCESS_DENIED: Path '{filepath}' resolves outside workspace '{self.workspace_path}'."
        return target, None

    @classmethod
    def _is_ignored_dir(cls, name):
        return name.startswith(".") or name in cls.IGNORED_DIRS

    def list_files(self, subpath="", max_depth=2):
        if not self.ops_config.get("allow_file_operations", True):
            return {"error": "File operations are disabled in allowed_operations.json"}
        target, err = self._resolve_safe_path(subpath)
        if err:
            return {"error": err}
        if not target.exists():
            return {"error": f"Path not found: {target}"}

        files_list = []
        truncated = False
        try:
            for root, dirs, files in os.walk(target):
                rel_root = pathlib.Path(root).relative_to(target)
                depth = 0 if str(rel_root) == "." else len(rel_root.parts)
                dirs[:] = sorted(d for d in dirs if not self._is_ignored_dir(d))
                if depth >= max_depth:
                    dirs[:] = []
                for d in dirs:
                    if depth + 1 <= max_depth:
                        rel_d = str(rel_root / d) if depth > 0 else d
                        files_list.append(rel_d + "/")
                for f in sorted(files):
                    if f.startswith("."):
                        continue
                    if depth + 1 <= max_depth:
                        rel_f = str(rel_root / f) if depth > 0 else f
                        files_list.append(rel_f)
                if len(files_list) >= 80:
                    truncated = True
                    break
            result = {"files": files_list[:80]}
            if truncated:
                result["truncated"] = True
            return result
        except Exception as e:
            return {"error": str(e)}

    def read_file(self, filepath, start_line=1, end_line=None):
        if not self.ops_config.get("allow_file_operations", True):
            return {"error": "File operations are disabled in allowed_operations.json"}
        target, err = self._resolve_safe_path(filepath)
        if err:
            return {"error": err}
        if not target.exists() or not target.is_file():
            return {"error": f"File not found: {filepath}"}
        try:
            raw_text = target.read_text(encoding='utf-8', errors='ignore')
            lines = raw_text.splitlines()
            total_lines = len(lines)
            if total_lines == 0:
                return {"content": "", "total_lines": 0, "start_line": 1, "end_line": 0, "truncated": False}
            s_idx = max(1, int(start_line or 1))
            if end_line is None:
                e_idx = min(total_lines, s_idx + 149)
            else:
                e_idx = min(total_lines, max(s_idx, int(end_line)))

            selected = []
            char_count = 0
            actual_end = s_idx - 1
            for offset, line in enumerate(lines[s_idx - 1 : e_idx]):
                if selected and char_count + len(line) + 1 > 4500:
                    break
                selected.append(line)
                char_count += len(line) + 1
                actual_end = s_idx + offset

            content = "\n".join(selected)
            truncated = actual_end < total_lines
            res = {
                "content": content,
                "total_lines": total_lines,
                "start_line": s_idx,
                "end_line": actual_end,
                "truncated": truncated,
            }
            if truncated:
                res["next_start_line"] = actual_end + 1
            return res
        except Exception as e:
            return {"error": str(e)}

    def create_file(self, filepath, content=""):
        if not self.ops_config.get("allow_file_operations", True):
            return {"success": False, "error": "File operations are disabled in allowed_operations.json"}
        target, err = self._resolve_safe_path(filepath)
        if err:
            return {"success": False, "error": err}
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding='utf-8')
            return {"success": True, "message": f"Successfully created file: {target}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def edit_file(self, filepath, content):
        if not self.ops_config.get("allow_file_operations", True):
            return {"success": False, "error": "File operations are disabled in allowed_operations.json"}
        target, err = self._resolve_safe_path(filepath)
        if err:
            return {"success": False, "error": err}
        try:
            if not target.exists():
                return {"success": False, "error": f"File does not exist: {filepath}"}
            backup_path = target.with_suffix(target.suffix + ".bak")
            backup_path.write_text(target.read_text(encoding='utf-8', errors='ignore'), encoding='utf-8')
            target.write_text(content, encoding='utf-8')
            return {"success": True, "message": f"Successfully updated file: {target}", "backup": str(backup_path)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def patch_file(self, filepath, old_text, new_text):
        """Surgically replaces a unique occurrence of old_text with new_text after backing up."""
        if not self.ops_config.get("allow_file_operations", True):
            return {"success": False, "error": "File operations are disabled in allowed_operations.json"}
        target, err = self._resolve_safe_path(filepath)
        if err:
            return {"success": False, "error": err}
        try:
            if not target.exists() or not target.is_file():
                return {"success": False, "error": f"File does not exist: {filepath}"}
            current = target.read_text(encoding='utf-8', errors='ignore')
            occurrences = current.count(old_text)
            if occurrences == 0:
                return {"success": False, "error": f"Target snippet not found in {filepath}. Read the file again and provide an exact match."}
            if occurrences > 1:
                return {"success": False, "error": f"Target snippet matched {occurrences} times in {filepath}. Provide more surrounding context for a unique match."}
            backup_path = target.with_suffix(target.suffix + ".bak")
            backup_path.write_text(current, encoding='utf-8')
            updated = current.replace(old_text, new_text, 1)
            target.write_text(updated, encoding='utf-8')
            return {"success": True, "message": f"Successfully patched file: {target}", "backup": str(backup_path)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def delete_file(self, filepath):
        if not self.ops_config.get("allow_file_operations", True):
            return {"success": False, "error": "File operations are disabled in allowed_operations.json"}
        target, err = self._resolve_safe_path(filepath)
        if err:
            return {"success": False, "error": err}
        try:
            if target.exists() and target.is_file():
                target.unlink()
                return {"success": True, "message": f"Successfully deleted file: {target}"}
            return {"success": False, "error": f"File not found: {filepath}"}
        except Exception as e:
            return {"error": str(e)}

    def _resolve_app_executable(self, app_name):
        """Resolves a desktop app name or alias to an executable path across PATH, Windows App Paths, and standard install dirs."""
        raw = str(app_name).strip().strip('"').strip("'")
        if not raw:
            return None

        if os.path.sep in raw or (os.path.altsep and os.path.altsep in raw):
            cand = pathlib.Path(raw)
            if not cand.is_absolute():
                cand = (self.workspace_path / cand).resolve()
            if cand.is_file():
                return str(cand)

        base = raw[:-4] if raw.lower().endswith(".exe") else raw
        norm_query = re.sub(r"[^a-z0-9]+", "", base.lower())
        tokens = [t for t in re.split(r"[^a-z0-9]+", base.lower()) if t]

        for candidate in (raw, f"{base}.exe" if os.name == "nt" and not raw.lower().endswith(".exe") else None):
            if candidate:
                found = shutil.which(candidate)
                if found:
                    return found

        if os.name != "nt":
            return None

        try:
            import winreg
        except ImportError:
            winreg = None

        if winreg is not None:
            app_paths_subkey = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
            best_score = 0
            best_path = None
            target_exe_name = f"{base}.exe".lower()

            def _extract_reg_exe(subkey_handle, subkey_name):
                try:
                    val, _ = winreg.QueryValueEx(subkey_handle, None)
                except OSError:
                    val = None
                if val:
                    expanded = os.path.expandvars(str(val).strip().strip('"'))
                    if os.path.isfile(expanded):
                        return expanded
                try:
                    dir_val, _ = winreg.QueryValueEx(subkey_handle, "Path")
                    if dir_val:
                        for d in str(dir_val).split(";"):
                            cand = os.path.join(os.path.expandvars(d.strip().strip('"')), subkey_name)
                            if os.path.isfile(cand):
                                return cand
                except OSError:
                    pass
                return None

            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    root_key = winreg.OpenKey(hive, app_paths_subkey, 0, winreg.KEY_READ)
                except OSError:
                    continue
                try:
                    idx = 0
                    while True:
                        try:
                            sub_name = winreg.EnumKey(root_key, idx)
                        except OSError:
                            break
                        idx += 1
                        sub_low = sub_name.lower()
                        sub_stem = sub_low[:-4] if sub_low.endswith(".exe") else sub_low
                        score = 0
                        if sub_low == target_exe_name or sub_stem == base.lower() or (norm_query and sub_stem == norm_query):
                            score = 100
                        elif len(norm_query) >= 3 and (norm_query in sub_stem or sub_stem in norm_query):
                            score = 70
                        else:
                            long_tokens = [t for t in tokens if len(t) >= 3]
                            if long_tokens and any(t in sub_stem or sub_stem in t for t in long_tokens):
                                score = 50
                        if score > best_score:
                            try:
                                with winreg.OpenKey(root_key, sub_name, 0, winreg.KEY_READ) as sk:
                                    exe_path = _extract_reg_exe(sk, sub_name)
                                    if exe_path:
                                        if score == 100:
                                            return exe_path
                                        best_score = score
                                        best_path = exe_path
                            except OSError:
                                pass
                finally:
                    winreg.CloseKey(root_key)

            if best_path:
                return best_path

        skip_exe_tokens = ("unins", "setup", "update", "installer", "crash", "helper", "reporter")
        skip_dir_names = {
            "temp", "tmp", "cache", "caches", "cache2", "crashreports",
            "crashdumps", "node_modules", "user data", "packages", "logs",
        }
        install_roots = []
        for env_var in ("ProgramFiles", "ProgramFiles(x86)"):
            val = os.environ.get(env_var)
            if val:
                install_roots.append(val)
        local_app = os.environ.get("LocalAppData")
        if local_app:
            install_roots.append(os.path.join(local_app, "Programs"))
            install_roots.append(local_app)

        best_fs_score = 0
        best_fs_path = None
        seen_roots = set()
        for root_dir in install_roots:
            if not root_dir or not os.path.isdir(root_dir):
                continue
            norm_root = os.path.normcase(os.path.abspath(root_dir))
            if norm_root in seen_roots:
                continue
            seen_roots.add(norm_root)
            for cur_root, dirs, files in os.walk(root_dir):
                rel = os.path.relpath(cur_root, root_dir)
                depth = 0 if rel == "." else rel.count(os.sep) + 1
                dirs[:] = [
                    d for d in dirs
                    if not d.startswith(".") and d.lower() not in skip_dir_names
                ]
                if depth >= 3:
                    dirs[:] = []
                for fname in files:
                    if not fname.lower().endswith(".exe"):
                        continue
                    stem = fname[:-4].lower()
                    if any(bad in stem for bad in skip_exe_tokens):
                        continue
                    norm_stem = re.sub(r"[^a-z0-9]+", "", stem)
                    score = 0
                    if stem == base.lower() or (norm_query and norm_stem == norm_query):
                        score = 100
                    elif len(norm_query) >= 4 and norm_query in norm_stem:
                        score = 60
                    if score > best_fs_score:
                        full_exe = os.path.join(cur_root, fname)
                        if score == 100:
                            return full_exe
                        best_fs_score = score
                        best_fs_path = full_exe

        return best_fs_path

    def launch_app(self, app_name, target=""):
        """Launches any desktop application non-blocking (optionally with a workspace file or URL)."""
        app = str(app_name).strip()
        if not app:
            return {"success": False, "error": "app_name cannot be empty."}

        t_str = str(target).strip() if target else ""
        resolved_target = ""
        if t_str:
            if t_str.startswith(("http://", "https://")):
                resolved_target = t_str
            else:
                resolved, err = self._resolve_safe_path(t_str)
                if err:
                    return {"success": False, "error": err}
                if not resolved.exists():
                    return {
                        "success": False,
                        "error": (
                            f"Target file not found: {t_str}. Create it first, or pass an 'https://...' URL as target."
                        ),
                    }
                resolved_target = str(resolved)

        if app.lower() in ("default", "browser", "web", "default_browser") and resolved_target.startswith(("http://", "https://")):
            try:
                webbrowser.open(resolved_target)
                return {"success": True, "message": f"Opened {resolved_target} in default web browser."}
            except Exception as e:
                return {"success": False, "error": str(e)}

        exe_path = self._resolve_app_executable(app)
        if not exe_path:
            return {
                "success": False,
                "error": (
                    f"Application '{app}' could not be located in PATH, Windows App Paths registry, "
                    "or standard install directories. Verify the exact executable or app name."
                ),
            }

        cmd_args = [exe_path]
        if resolved_target:
            cmd_args.append(resolved_target)
        try:
            subprocess.Popen(cmd_args, cwd=self.workspace_path)
            return {
                "success": True,
                "message": f"Launched {app} ({exe_path})" + (f" with {t_str}" if t_str else ""),
                "executable": exe_path,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def open_notepad(self, filepath):
        """Alias for launching Notepad on an existing workspace file."""
        return self.launch_app("notepad.exe", filepath)

    def run_command(self, command):
        """Executes a shell command if allowed, or flags for dynamic authorization."""
        if not self.ops_config.get("allow_shell_execution", True):
            return {"error": "Shell execution is disabled in allowed_operations.json"}

        allowed_prefixes = self.ops_config.get("allowed_commands_prefix", [])
        cmd_lower = command.strip().lower()
        is_allowed = any(cmd_lower.startswith(prefix.lower()) for prefix in allowed_prefixes)

        if not is_allowed:
            # Extract root command prefix (e.g. 'npm' from 'npm install')
            first_word = command.strip().split()[0] if command.strip() else ""
            return {"error": "PERMISSION_REQUIRED", "prefix": first_word, "command": command}

        timeout = self.ops_config.get("max_subprocess_timeout", 30)
        try:
            res = subprocess.run(
                command,
                shell=True,
                cwd=self.workspace_path,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            return {
                "exit_code": res.returncode,
                "stdout": res.stdout.strip(),
                "stderr": res.stderr.strip()
            }
        except Exception as e:
            return {"error": str(e)}

    def search_files(self, query):
        results = []
        q = query.lower()
        try:
            for root, dirs, files in os.walk(self.workspace_path):
                dirs[:] = [d for d in dirs if not self._is_ignored_dir(d)]
                for f in files:
                    if f.startswith("."):
                        continue
                    if q in f.lower():
                        p = pathlib.Path(root) / f
                        results.append(str(p.relative_to(self.workspace_path)))
                        if len(results) >= 50:
                            return {"matches": results}
            return {"matches": results}
        except Exception as e:
            return {"error": str(e)}

    def grep_text(self, pattern, subpath="", file_ext="", max_matches=30):
        """Searches file contents across a file or workspace folder, pruning build/cache dirs."""
        target, err = self._resolve_safe_path(subpath)
        if err:
            return {"error": err}
        if not target.exists():
            return {"error": f"Path not found: {subpath}"}
        try:
            regex = re.compile(pattern, re.IGNORECASE)
        except re.error:
            regex = re.compile(re.escape(pattern), re.IGNORECASE)

        ext_filter = file_ext.lower().lstrip(".") if file_ext else ""

        def _collect_files():
            if target.is_file():
                return [target]
            candidates = []
            for root, dirs, files in os.walk(target):
                dirs[:] = [d for d in dirs if not self._is_ignored_dir(d)]
                for f in sorted(files):
                    if f.startswith("."):
                        continue
                    if ext_filter and not f.lower().endswith("." + ext_filter):
                        continue
                    candidates.append(pathlib.Path(root) / f)
            return candidates

        def _scan(compiled_rx, candidates):
            found = []
            for p in candidates:
                try:
                    if p.stat().st_size > 512_000:
                        continue
                    text = p.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                for idx, line in enumerate(text.splitlines(), start=1):
                    if compiled_rx.search(line):
                        found.append(
                            {
                                "file": str(p.relative_to(self.workspace_path)),
                                "line": idx,
                                "text": line.strip()[:180],
                            }
                        )
                        if len(found) >= max_matches:
                            return found, True
            return found, False

        try:
            candidates = _collect_files()
            matches, truncated = _scan(regex, candidates)
            if not matches and any(ch in pattern for ch in "()[]+*?"):
                literal_rx = re.compile(re.escape(pattern), re.IGNORECASE)
                matches, truncated = _scan(literal_rx, candidates)
            return {"matches": matches, "truncated": truncated}
        except Exception as e:
            return {"error": str(e)}

    def get_git_status(self):
        return self.run_command("git status --porcelain")

    def get_git_diff(self):
        return self.run_command("git diff")

    def analyze_project(self):
        languages = set()
        frameworks = set()
        configs = []

        ext_lang = {
            ".py": "Python",
            ".dart": "Dart",
            ".kt": "Kotlin",
            ".kts": "Kotlin",
            ".java": "Java",
            ".js": "JavaScript",
            ".ts": "TypeScript",
            ".go": "Go",
            ".rs": "Rust",
            ".swift": "Swift",
        }
        config_fw = {
            "pubspec.yaml": ("Flutter / Dart", "Dart"),
            "pom.xml": ("Maven / Java", "Java"),
            "build.gradle": ("Gradle / Android", "Java/Kotlin"),
            "build.gradle.kts": ("Gradle Kotlin DSL / Android", "Kotlin"),
            "settings.gradle": ("Gradle", None),
            "settings.gradle.kts": ("Gradle", None),
            "androidmanifest.xml": ("Android", None),
            "package.json": ("Node.js / JavaScript", "JavaScript"),
            "tsconfig.json": ("TypeScript", "TypeScript"),
            "pyproject.toml": ("Python", "Python"),
            "requirements.txt": ("Python", "Python"),
            "go.mod": ("Go", "Go"),
            "cargo.toml": ("Rust", "Rust"),
            "cmakelists.txt": ("CMake / C++", "C/C++"),
            "dockerfile": ("Docker", None),
            "docker-compose.yml": ("Docker", None),
            "podfile": ("iOS / CocoaPods", "Swift/ObjC"),
        }

        for root, dirs, files in os.walk(self.workspace_path):
            rel_root = pathlib.Path(root).relative_to(self.workspace_path)
            depth = 0 if str(rel_root) == "." else len(rel_root.parts)
            dirs[:] = [d for d in dirs if not self._is_ignored_dir(d)]
            if depth >= 2:
                dirs[:] = []
            for f in files:
                low = f.lower()
                rel_file = str(rel_root / f) if depth > 0 else f
                if low in config_fw:
                    fw, lang = config_fw[low]
                    frameworks.add(fw)
                    if lang:
                        languages.add(lang)
                    if rel_file not in configs:
                        configs.append(rel_file)
                for ext, lang in ext_lang.items():
                    if low.endswith(ext):
                        languages.add(lang)

        return {
            "workspace": str(self.workspace_path),
            "languages": sorted(languages),
            "frameworks": sorted(frameworks),
            "key_configs": sorted(configs)[:20],
        }
