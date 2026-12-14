import { Link } from "react-router-dom";
import { Alert, PageHeader, Section } from "../components/ui";
import { cloudDriveConfig } from "../lib/cloudDrive";

export function GuidePage() {
  return (
    <>
      <PageHeader
        title="校内试用指南"
        description="普通成员首次使用：登录、个人盘、CPU 工作区、终端/VS Code、停止与再次启动。"
        actions={<Link className="btn btn-ghost" to="/">返回总览</Link>}
      />
      <Alert tone="info" title="适用范围">
        本指南面向受邀的校内普通成员。首轮使用管理员配置的默认出网权限；不自行更改网络策略。GPU 临时额度仍属试点，到期回收是否自动执行以页面状态和管理员说明为准。
      </Alert>

      <Section title="1. 首次登录">
        <ol className="plain-list">
          <li>在校园网内打开门户，使用实验室账号登录。已开通校外访问的成员可按管理员说明接入 VPN。</li>
          <li>登录后进入“总览”，确认姓名、成员等级和账号状态；首次登录可能需要等待管理员登记。</li>
          <li>如页面提示个人盘未配置/配置中/失败、账号未登记或额度未就绪，请按提示前往个人磁盘或联系管理员，不要反复点击创建。</li>
        </ol>
      </Section>

      <Section title="2. 等待个人盘就绪">
        <ol className="plain-list">
          <li>在“总览”或“个人磁盘”查看个人盘状态；只有显示“就绪”且容量已配置时才可创建工作区。</li>
          <li>显示“配置中/等待”时请等待，不要反复创建工作区；显示“失败”时联系管理员。</li>
          <li>个人文件放在 <code>/home/&lt;你的用户名&gt;</code>。该目录在停止、重新启动后保留。</li>
          <li>“我的文件”（实验室网盘 Nextcloud）是另一处个人文件空间，使用同一实验室账号登录；它不等同于工作区个人盘。</li>
        </ol>
      </Section>

      <Section title="3. 创建 CPU 工作区">
        <ol className="plain-list">
          <li>在“总览”找到“CPU 池”卡片（申请页对应“CPU 工作区”），确认个人盘就绪且额度内可直接创建后点击“创建工作区”。</li>
          <li>在官方 Coder 页面选择 CPU 模板，按账号剩余额度填写 CPU/内存；不需要 GPU 时不要选择 GPU 规格。</li>
          <li>点击创建并等待状态变为运行中。首次启动可能需要几十秒；不要连续重复点击。</li>
        </ol>
      </Section>

      <Section title="4. 进入终端与 VS Code Web">
        <ol className="plain-list">
          <li>打开“我的工作区”，找到运行中的工作区，点击“查看连接方式”。</li>
          <li>“网页终端”在浏览器中直接打开终端；“VS Code Web”打开浏览器版编辑器。</li>
          <li>两者都以你的个人盘为工作目录；可在终端执行 <code>pwd</code> 确认位于 <code>/home/&lt;用户名&gt;</code>。</li>
          <li>SSH/桌面 VS Code 如未配置，按页面提示前往 Coder；门户不会代替客户端执行命令。</li>
        </ol>
      </Section>

      <Section title="5. 停止与再次启动">
        <ol className="plain-list">
          <li>先保存文件到个人盘，关闭正在运行的长任务；在官方 Coder 工作区页面点击停止。</li>
          <li>停止后个人文件保留；CPU/内存/GPU 额度在实际停止并由系统确认回收后释放，界面短暂显示占用是正常的。</li>
          <li>需要继续时，在 Coder 中选择同一工作区启动；不要删除工作区，删除不会保留运行环境。</li>
          <li>临时 GPU 额度到期后，仅依赖临时额度的工作区可能被停止或拒绝重启；请按工作区详情提示保存进度并联系管理员续期。</li>
        </ol>
      </Section>

      <Section title="6. 我的文件、公共数据集、公共模型与论文归档">
        <ol className="plain-list">
          <li><strong>我的文件</strong>：总览或导航进入，使用同一实验室账号。用于个人文件，不等同于工作区 <code>/home/&lt;用户名&gt;</code>。</li>
          {cloudDriveConfig().libraryEnabled ? (
            <li><strong>公共数据集 / 公共模型</strong>：在对应页面点“上传资料”；发布后在工作区 <code>/datasets</code>、<code>/models</code> 只读使用，同名冲突保留原件。上传即公开共享，论文请勿放入公共库。</li>
          ) : (
            <li><strong>公共数据集 / 公共模型</strong>：目录内上传页尚未切换。有权限的同学可在“我的文件”根目录的 <code>datasets</code>、<code>models</code> 浏览；上传位置是 <code>Library Uploads/datasets</code> 或 <code>Library Uploads/models</code>，回执在 <code>Library Uploads/results</code>。上传即公开共享，论文请勿放入。是否能访问以网盘内实际权限为准。</li>
          )}
          {cloudDriveConfig().papersEnabled ? (
            <li><strong>论文归档</strong>：包括毕业论文和已发表的期刊、会议等小论文，可按篇提交；学生只看自己的论文，教师确认归档；论文不进入公共库。</li>
          ) : (
            <li><strong>论文归档</strong>：尚未接入，当前不能通过门户提交或确认论文；论文不要放入公共数据集或公共模型{cloudDriveConfig().libraryEnabled ? "。" : "或 Library Uploads。"}</li>
          )}
        </ol>
      </Section>

      <Section title="遇到问题时">
        <ul className="plain-list">
          <li>个人盘未就绪、容量不足、账号停用或额度不正确：联系管理员，不要自行删除 PVC 或个人文件。</li>
          <li>连接失败：先确认工作区为运行中，再刷新页面；仍失败时提供工作区名称、时间和页面错误截图。</li>
          <li>需要出网/安装软件：先按校内默认权限尝试；确实需要额外网络时联系管理员，不要尝试绕过网络策略。</li>
        </ul>
      </Section>
    </>
  );
}
