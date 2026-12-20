/**
 * 入口异步响应的复看守卫。
 * 快速切换入口、资料被删除或账号切走后，旧请求的迟到响应不能写回当前界面。
 */
export class ReplayGuard {
  private revision = 0

  /** 开始一次新请求；此前所有未完成请求立即失效。 */
  begin(): number {
    this.revision += 1
    return this.revision
  }

  /** 主动作废进行中的请求（删除、收起、切号），不产生新的有效请求。 */
  invalidate(): number {
    this.revision += 1
    return this.revision
  }

  /** 只有最近一次请求（或最近一次作废后的请求）可以写回。 */
  isCurrent(token: number): boolean {
    return token === this.revision
  }
}
