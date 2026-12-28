# frontend

- Vue3 + TypeScript + Vite，无组件库；样式 token 在 src/style.css（B 版 Apple 浅/深）
- 图标用 Iconsax Linear 风格内联 SVG（24px 网格、统一描边），不混其他图标库
- feature 与 story 必须两个独立输入框
- 未实现功能如实标注（如 Allure 待接），不做假按钮
- 登录 Token 存 localStorage，api() 自动带 Authorization，401 回登录页；下载走带 token 的 blob
- 填写说明与字段 ? 帮助内容来自后端 /api/tools/field-guide，不在前端另写一份
- 构建：npm run build（含 vue-tsc 类型检查）
