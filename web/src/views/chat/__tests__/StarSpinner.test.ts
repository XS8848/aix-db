import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import StarSpinner from '../StarSpinner.vue'

describe('StarSpinner', () => {
  it('renders SVG with default size 24', () => {
    const wrapper = mount(StarSpinner)
    const svg = wrapper.find('svg')
    expect(svg.exists()).toBe(true)
    expect(svg.attributes('width')).toBe('24')
    expect(svg.attributes('height')).toBe('24')
    expect(svg.attributes('viewBox')).toBe('0 0 24 24')
  })

  it('renders with custom size', () => {
    const wrapper = mount(StarSpinner, { props: { size: 48 } })
    const svg = wrapper.find('svg')
    expect(svg.attributes('width')).toBe('48')
    expect(svg.attributes('height')).toBe('48')
  })

  it('renders 5 star groups (center + 4 orbiting)', () => {
    const wrapper = mount(StarSpinner)
    const groups = wrapper.findAll('.star-group')
    expect(groups).toHaveLength(5)
  })

  it('has star-path class on all paths', () => {
    const wrapper = mount(StarSpinner)
    const paths = wrapper.findAll('.star-path')
    expect(paths).toHaveLength(5)
    paths.forEach((p) => {
      expect(p.attributes('fill')).toBe('#b1adf3')
    })
  })

  it('has correct class on root element', () => {
    const wrapper = mount(StarSpinner)
    expect(wrapper.classes()).toContain('star-spinner')
  })
})
