# Usage

## Quickstart

```python
from msg_parser import MsOxMessage

msg = MsOxMessage("path/to/email.msg")

print(msg.subject)
print(msg.sender)
print(msg.to, msg.cc)
print(msg.sent_date)

# Body views (msg.body prefers HTML -> plain text -> lazy RTF fallback)
print(msg.plain_body)
print(msg.html_body)

# Extract binary file attachments safely
saved_attachments = msg.save_attachments("./attachments")

# Export clean summary dict or valid UTF-8 JSON
summary = msg.to_dict()
json_string = msg.get_message_as_json()

# Convert to RFC 2822 EML and get the saved path
eml_path = msg.save_email_file("./output")
print(f"Saved EML to {eml_path}")
```

## Parsing from memory

```python
from msg_parser import MsOxMessage

msg = MsOxMessage.from_bytes(raw_msg_bytes)
```

## Command-line interface

```bash
msg_parser -i email.msg                          # pretty JSON to stdout
msg_parser -i email.msg --json --compact         # single-line JSON
msg_parser -i email.msg --include-attachments    # include base64 attachment data
msg_parser -i email.msg -e ./output/             # save EML with sanitized subject
msg_parser -i email.msg -e ./output/message.eml  # save EML to explicit path
msg_parser -i email.msg --attachments ./files/   # extract binary attachments
python -m msg_parser --version                   # show installed version
```

See the runnable scripts under `examples/` for more complete patterns.
