// Dựng request mẫu của một model theo từng ngôn ngữ, và bản Markdown để dán cho trợ lý viết code. Mọi thứ lấy từ content.ts nên không lệch với phần giải thích bên cạnh.
import type { ModelId } from '../../api'
import { dump } from '../../lib'
import { MODELS, modelTitle } from '../../models'
import { ERRORS, MODEL_DOCS } from './content'

export type Lang = 'json' | 'curl' | 'python' | 'spring'
export const LANGS: { id: Lang; name: string }[] = [{ id: 'json', name: 'JSON' }, { id: 'curl', name: 'curl' }, { id: 'python', name: 'Python' }, { id: 'spring', name: 'Spring AI' }]
export const baseUrl = () => `${window.location.origin}/v1`

// ví dụ trên trang có mục "… còn 1 mục" cho gọn; đưa vào code chạy được thì phải bỏ
function runnable(value: unknown): unknown {
  if (Array.isArray(value)) return value.filter((x) => !(typeof x === 'string' && x.startsWith('… '))).map(runnable)
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, runnable(v)]))
  return value
}

const CHAT_REQUEST = {
  model: 'trat-chat',
  messages: [{ role: 'system', content: 'Bạn là trợ lý tra cứu văn bản. Trả lời ngắn gọn bằng tiếng Việt.' }, { role: 'user', content: 'Có công điện nào về vụ cháy bãi giữ xe không?' }],
  tools: [{ type: 'function', function: { name: 'search_documents', description: 'Tìm văn bản theo từ khoá.', parameters: { type: 'object', properties: { query: { type: 'string', description: 'Từ khoá' } }, required: ['query'] } } }],
}
const PICTURES: ModelId[] = ['trat-ocr', 'trat-sign-layout']

// data: dữ liệu thay cho ví dụ của model
export function curlOf(model: ModelId, data?: Record<string, unknown>): string {
  const doc = MODEL_DOCS[model]
  let request: Record<string, unknown> = CHAT_REQUEST
  if (doc.request) {
    const tag = doc.data ? `<du_lieu>${JSON.stringify(runnable(data ?? doc.data))}</du_lieu>` : null
    request = tag ? { model, messages: [{ role: 'user', content: PICTURES.includes(model) ? [{ type: 'text', text: tag }, { type: 'image_url', image_url: { url: 'data:image/jpeg;base64,<ảnh trang 1>' } }] : tag }] } : runnable(doc.request) as Record<string, unknown>
  }
  return `curl ${baseUrl()}/chat/completions \\\n  -H "Authorization: Bearer $KEY" \\\n  -H "Content-Type: application/json" \\\n  -d @- <<'JSON'\n${dump(request, 0, 66)}\nJSON`
}

// JSON sang cách viết của Python
const py = (value: unknown) => dump(runnable(value), 0, 66).replace(/("(?:[^"\\]|\\.)*")|\btrue\b|\bfalse\b|\bnull\b/g, (m, text) => text ?? { true: 'True', false: 'False', null: 'None' }[m as 'true']!)

export function pythonOf(model: ModelId): string {
  const doc = MODEL_DOCS[model]
  const head = `import ${PICTURES.includes(model) ? 'base64\nimport json' : 'json'}\nfrom openai import OpenAI\n\nclient = OpenAI(\n    base_url="${baseUrl()}",\n    api_key="<key>",\n)\n`
  if (model === 'trat-chat') {
    return `${head}
messages = ${py(CHAT_REQUEST.messages)}
tools = ${py(CHAT_REQUEST.tools)}

while True:
    reply = client.chat.completions.create(
        model="trat-chat", messages=messages, tools=tools)
    message = reply.choices[0].message
    if not message.tool_calls:
        break
    messages.append(message)
    for call in message.tool_calls:
        # run_tool là hàm của ứng dụng: chạy công cụ, trả dữ liệu
        found = run_tool(call.function.name,
                         json.loads(call.function.arguments))
        messages.append({"role": "tool", "tool_call_id": call.id,
                         "content": json.dumps(found, ensure_ascii=False)})
print(message.content)`
  }
  if (!doc.data) {
    const { messages, response_format } = doc.request as { messages: unknown; response_format: unknown }
    return `${head}
reply = client.chat.completions.create(
    model="${model}",
    messages=${py(messages).replace(/\n/g, '\n    ')},
    response_format=${py(response_format).replace(/\n/g, '\n    ')},
    extra_body={"chat_template_kwargs": {"enable_thinking": False}},
)
result = json.loads(reply.choices[0].message.content)
print(result)`
  }
  const picture = PICTURES.includes(model)
  const content = picture ? `[
        {"type": "text", "text": data},
        {"type": "image_url",
         "image_url": {"url": f"data:image/jpeg;base64,{page}"}},
    ]` : 'data'
  return `${head}
${picture ? 'page = base64.b64encode(open("trang-1.jpg", "rb").read()).decode()\n' : ''}data = "<du_lieu>" + json.dumps(${py(doc.data)}, ensure_ascii=False) + "</du_lieu>"

reply = client.chat.completions.create(
    model="${model}",
    messages=[{"role": "user", "content": ${content}}],
)
result = json.loads(reply.choices[0].message.content)
print(result)`
}

// theo tài liệu Spring AI 2.1 (docs.spring.io, đọc ngày 25/12/2026); bản 1.x khác hai dòng cấu hình như chú thích trong mẫu
export function springOf(model: ModelId): string {
  const picture = PICTURES.includes(model)
  const props = `# application.properties, Spring AI 2
# Spring AI 1.x: base-url bỏ /v1, tên model đặt ở chat.options.model
spring.ai.openai.base-url=${baseUrl()}
spring.ai.openai.api-key=\${TRAT_KEY}
spring.ai.openai.chat.model=${model}
`
  if (model === 'trat-chat') {
    return `${props}
// Java: phương thức có @Tool là công cụ Trát được gọi
class DocumentTools {
    @Tool(description = "Tìm văn bản theo từ khoá.")
    List<Document> searchDocuments(String query) {
        return documents.search(query);
    }
}

String answer = chatClient.prompt()
    .system("Bạn là trợ lý tra cứu văn bản.")
    .user(question)
    .tools(new DocumentTools())
    .call()
    .content();`
  }
  if (model === 'trat-form') {
    return `${props}
// Java: record là khuôn cần điền
record Registration(
    @JsonProperty(required = true) String organization,
    @JsonProperty(required = true) String startDate) {}

var converter = new BeanOutputConverter<>(Registration.class);
var options = OpenAiChatOptions.builder()
    .model("trat-form")
    .responseFormat(ResponseFormat.builder()
        .type(ResponseFormat.Type.JSON_SCHEMA)
        .jsonSchema(converter.getJsonSchema())
        .build())
    .build();
String question = "Điền các trường của đơn. Không ghi thì để null.\\n"
    + "<du_lieu>" + text + "</du_lieu>";

String content = chatModel.call(new Prompt(question, options))
    .getResult().getOutput().getText();
Registration form = converter.convert(content);`
  }
  return `${props}
// Java: data là object hay Map theo đúng tên trường ở mục Gửi gì
String json = objectMapper.writeValueAsString(data);

String content = chatClient.prompt()
    .user(u -> u${picture ? '\n        ' : ''}.text("{body}")${picture ? '\n        ' : ''}.param("body", "<du_lieu>" + json + "</du_lieu>")${picture ? '\n        .media(MimeTypeUtils.IMAGE_JPEG, new FileSystemResource("trang-1.jpg"))' : ''})
    .call()
    .content();

JsonNode result = objectMapper.readTree(content);`
}

// ---------- chép cho AI ----------

function intro(): string {
  return `# Trát API

Trát đọc văn bản hành chính tiếng Việt, gọi theo chuẩn API của OpenAI.

- Địa chỉ: POST ${baseUrl()}/chat/completions
- Header: Authorization: Bearer <key>, Content-Type: application/json
- Mười model nhận dữ liệu: tin nhắn user chứa một JSON đặt giữa hai thẻ <du_lieu> và </du_lieu>. choices[0].message.content là chuỗi chứa JSON, phải parse thêm một lần.
- trat-form và trat-chat gọi như model trò chuyện thường, có thêm response_format hay tools.
- Văn bản quét: gọi trat-ocr lấy chữ trước, rồi đưa chữ vào model khác.
- Lỗi trả về dạng {"error": {"message", "type", "code"}}: ${ERRORS.map(([code, title]) => `${code} ${title}`).join('; ')}.
- Response có trường warning nghĩa là request thiếu thẻ <du_lieu>.
`
}

function section(model: ModelId): string {
  const doc = MODEL_DOCS[model]
  const rows = (list: [string, string, string, string][]) => list.map(([name, type, need, text]) => `- ${name} (${type}${need ? ', cần' : ''}): ${text}`).join('\n')
  const json = (title: string, value: unknown) => `${title}\n\`\`\`json\n${dump(value, 0, 100)}\n\`\`\``
  const parts = [`## ${model}: ${modelTitle(model)}`, doc.lead, `### Gửi\n${rows(doc.send)}`, `### Nhận\n${doc.getLead ? `${doc.getLead}\n` : ''}${rows(doc.get)}`]
  if (doc.flow) parts.push(`### Một lượt hỏi có tra dữ liệu\n${doc.flow.map((x, i) => `${i + 1}. ${x}`).join('\n')}`)
  parts.push(`### Lưu ý\n${doc.notes.map((x) => `- ${x}`).join('\n')}`)
  if (doc.request) parts.push(json('Request mẫu', doc.request))
  if (doc.data && Object.keys(doc.data).length) parts.push(json('JSON giữa hai thẻ <du_lieu>', doc.data))
  if (doc.response) parts.push(json('Kết quả, sau khi parse content', doc.response))
  doc.turns?.forEach(([title, note, value]) => parts.push(json(`${title}, ${note}`, value)))
  return parts.join('\n\n')
}

export const markdown = (model: ModelId | null) => [intro(), ...(model ? [section(model)] : MODELS.map((m) => section(m.id)))].join('\n')
